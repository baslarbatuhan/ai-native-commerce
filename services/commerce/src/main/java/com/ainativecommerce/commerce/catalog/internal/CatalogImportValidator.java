package com.ainativecommerce.commerce.catalog.internal;

import com.ainativecommerce.commerce.catalog.CatalogImportException;
import com.ainativecommerce.commerce.catalog.CategoryImport;
import com.ainativecommerce.commerce.catalog.ProductImport;
import com.fasterxml.jackson.annotation.JsonInclude;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.TreeMap;
import java.util.TreeSet;
import java.util.function.Function;
import java.util.stream.Collectors;
import org.springframework.stereotype.Component;
import org.springframework.transaction.annotation.Transactional;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;
import tools.jackson.databind.node.ArrayNode;
import tools.jackson.databind.node.ObjectNode;

/**
 * Checks an import before anything is written (ADR-0004, ADR-0005). All problems are collected and reported
 * together in one {@link CatalogImportException}.
 *
 * <ul>
 *   <li>every category and product satisfies {@code contracts/seed/catalog-import.v1.schema.json} (key and SKU
 *       patterns, HTTPS image URIs, snake_case attribute keys, non-empty texts, ...), whatever the entry point.
 *       This is the single source of truth for the per-field rules, so a Java caller can never produce an outbox
 *       payload that violates the event schema;
 *   <li>every price is in the catalog base currency ({@code anc.catalog.currency});
 *   <li>category keys and product SKUs are unique within the batch;
 *   <li>every category's parent key (its key prefix) is a category of the batch;
 *   <li>every category name yields a slug, and category slugs are unique across both locales, over the batch plus
 *       the stored categories (a stored row with the same key as a batch entry is excluded, because the entry
 *       replaces its slugs). A category moved to a new key with an unchanged name therefore collides with its old
 *       row and fails here;
 *   <li>every product's category key is a category of the batch or a stored category.
 * </ul>
 */
@Component
class CatalogImportValidator {

    private static final ContractSchema IMPORT_SCHEMA = ContractSchema.load(ContractSchema.CATALOG_IMPORT_V1);

    /** Serializes commands in the import-file shape: absent optional members are omitted, never {@code null}. */
    private static final JsonMapper IMPORT_SHAPE = JsonMapper.builder()
            .changeDefaultPropertyInclusion(inclusion -> inclusion.withValueInclusion(JsonInclude.Include.NON_NULL))
            .build();

    private final CategoryRepository categories;
    private final CatalogProperties properties;

    CatalogImportValidator(CategoryRepository categories, CatalogProperties properties) {
        this.categories = categories;
        this.properties = properties;
    }

    @Transactional(readOnly = true)
    public void validate(List<CategoryImport> categoryImports, List<ProductImport> productImports) {
        List<String> problems = new ArrayList<>();
        checkContract(categoryImports, productImports, problems);
        checkDuplicates(categoryImports, CategoryImport::key, "category key", problems);
        checkDuplicates(productImports, ProductImport::sku, "product SKU", problems);
        checkParents(categoryImports, problems);
        checkCategorySlugs(categoryImports, problems);
        checkCurrencies(productImports, problems);
        checkProductCategories(categoryImports, productImports, problems);
        if (!problems.isEmpty()) {
            throw new CatalogImportException(problems);
        }
    }

    /**
     * Validates each item as a one-item import document, so a problem names the item it belongs to. The wrapper's
     * JSON pointer prefix ({@code /categories/0}, {@code /products/0}) is dropped from the messages.
     */
    private static void checkContract(
            List<CategoryImport> categoryImports, List<ProductImport> productImports, List<String> problems) {
        for (CategoryImport category : categoryImports) {
            validateItem("categories", category, problems, "Category '" + category.key() + "'");
        }
        for (ProductImport product : productImports) {
            validateItem("products", product, problems, "Product '" + product.sku() + "'");
        }
    }

    private static void validateItem(String member, Object item, List<String> problems, String label) {
        ObjectNode document = IMPORT_SHAPE.createObjectNode();
        document.put("formatVersion", 1);
        ArrayNode categoriesArray = document.putArray("categories");
        ArrayNode productsArray = document.putArray("products");
        JsonNode itemNode = IMPORT_SHAPE.valueToTree(item);
        (member.equals("categories") ? categoriesArray : productsArray).add(itemNode);
        String prefix = "/" + member + "/0";
        for (String violation : IMPORT_SCHEMA.validate(document)) {
            problems.add(label + " violates " + ContractSchema.CATALOG_IMPORT_V1 + ": "
                    + violation.replace(prefix + "/", "/").replace(prefix + ":", ":"));
        }
    }

    private static <T> void checkDuplicates(
            List<T> items, Function<T, String> key, String label, List<String> problems) {
        Set<String> seen = new HashSet<>();
        Set<String> duplicates = new TreeSet<>();
        for (T item : items) {
            if (!seen.add(key.apply(item))) {
                duplicates.add(key.apply(item));
            }
        }
        duplicates.forEach(d -> problems.add("Duplicate " + label + " '" + d + "'"));
    }

    private static void checkParents(List<CategoryImport> categoryImports, List<String> problems) {
        Set<String> keys = categoryImports.stream().map(CategoryImport::key).collect(Collectors.toSet());
        for (CategoryImport category : categoryImports) {
            String parentKey = category.parentKey();
            if (parentKey != null && !keys.contains(parentKey)) {
                problems.add(
                        "Category '" + category.key() + "' needs its parent '" + parentKey + "' in the same import");
            }
        }
    }

    private void checkCategorySlugs(List<CategoryImport> categoryImports, List<String> problems) {
        if (categoryImports.isEmpty()) {
            return;
        }
        Set<String> batchKeys =
                categoryImports.stream().map(CategoryImport::key).collect(Collectors.toSet());
        // slug -> keys of the categories using it (in either locale)
        Map<String, Set<String>> owners = new TreeMap<>();
        for (CategorySlugs stored : categories.findAllSlugs()) {
            if (!batchKeys.contains(stored.key())) {
                claim(owners, stored.slugEn(), stored.key());
                claim(owners, stored.slugTr(), stored.key());
            }
        }
        for (CategoryImport category : categoryImports) {
            String slugEn = Slugger.categorySlug(category.name().en());
            String slugTr = Slugger.categorySlug(category.name().tr());
            if (slugEn.isEmpty() || slugTr.isEmpty()) {
                problems.add(
                        "Category '" + category.key() + "' has a name without letters or digits, so it has no slug");
                continue;
            }
            claim(owners, slugEn, category.key());
            claim(owners, slugTr, category.key());
        }
        owners.forEach((slug, keys) -> {
            if (keys.size() > 1) {
                problems.add("Category slug '" + slug + "' is used by more than one category: " + keys);
            }
        });
    }

    private static void claim(Map<String, Set<String>> owners, String slug, String key) {
        owners.computeIfAbsent(slug, s -> new TreeSet<>()).add(key);
    }

    private void checkCurrencies(List<ProductImport> productImports, List<String> problems) {
        for (ProductImport product : productImports) {
            if (!product.price().currency().equals(properties.currency())) {
                problems.add("Product '" + product.sku() + "' is priced in "
                        + product.price().currencyCode() + ", but the catalog currency is "
                        + properties.currency().getCurrencyCode());
            }
        }
    }

    private void checkProductCategories(
            List<CategoryImport> categoryImports, List<ProductImport> productImports, List<String> problems) {
        Set<String> known = categoryImports.stream().map(CategoryImport::key).collect(Collectors.toSet());
        Set<String> missing = productImports.stream()
                .map(ProductImport::categoryKey)
                .filter(key -> !known.contains(key))
                .collect(Collectors.toCollection(TreeSet::new));
        if (missing.isEmpty()) {
            return;
        }
        categories.findAllByKeyIn(missing).forEach(stored -> missing.remove(stored.key()));
        Map<String, List<String>> skusByMissingKey = new LinkedHashMap<>();
        for (ProductImport product : productImports) {
            if (missing.contains(product.categoryKey())) {
                skusByMissingKey
                        .computeIfAbsent(product.categoryKey(), k -> new ArrayList<>())
                        .add(product.sku());
            }
        }
        skusByMissingKey.forEach((key, skus) -> problems.add("Unknown category '" + key + "' (products " + skus + ")"));
    }
}
