package com.ainativecommerce.commerce.catalog.internal;

import com.ainativecommerce.commerce.catalog.CatalogImport;
import com.ainativecommerce.commerce.catalog.CatalogImportBatch;
import com.ainativecommerce.commerce.catalog.CatalogImportException;
import com.ainativecommerce.commerce.catalog.CategoryImport;
import com.ainativecommerce.commerce.catalog.ImportReport;
import com.ainativecommerce.commerce.catalog.ProductImport;
import com.ainativecommerce.commerce.catalog.ProductUpserted;
import com.ainativecommerce.commerce.catalog.UpsertResult;
import java.time.Clock;
import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.context.ApplicationEventPublisher;
import org.springframework.stereotype.Service;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.support.TransactionTemplate;

/**
 * Implements {@link CatalogImport}. Transactions are demarcated explicitly with a {@link TransactionTemplate}: one
 * for all categories of a call, then one per product, so a failing product never rolls back the others.
 */
@Service
class CatalogImportService implements CatalogImport {

    private static final Logger log = LoggerFactory.getLogger(CatalogImportService.class);

    private final CategoryRepository categories;
    private final ProductRepository products;
    private final CatalogImportValidator validator;
    private final ApplicationEventPublisher events;
    private final TransactionTemplate transactions;
    private final Clock clock;

    CatalogImportService(
            CategoryRepository categories,
            ProductRepository products,
            CatalogImportValidator validator,
            ApplicationEventPublisher events,
            PlatformTransactionManager transactionManager,
            ObjectProvider<Clock> clock) {
        this.categories = categories;
        this.products = products;
        this.validator = validator;
        this.events = events;
        this.transactions = new TransactionTemplate(transactionManager);
        this.clock = clock.getIfAvailable(Clock::systemUTC);
    }

    @Override
    public ImportReport importCatalog(CatalogImportBatch batch) {
        validator.validate(batch.categories(), batch.products());
        List<UpsertResult> categoryResults = writeCategories(batch.categories());
        List<UpsertResult> productResults = new ArrayList<>(batch.products().size());
        for (ProductImport product : batch.products()) {
            productResults.add(writeProduct(product));
        }
        ImportReport report = ImportReport.of(categoryResults, productResults);
        log.atInfo()
                .addKeyValue("categoriesCreated", report.categoriesCreated())
                .addKeyValue("categoriesUpdated", report.categoriesUpdated())
                .addKeyValue("categoriesUnchanged", report.categoriesUnchanged())
                .addKeyValue("productsCreated", report.productsCreated())
                .addKeyValue("productsUpdated", report.productsUpdated())
                .addKeyValue("productsUnchanged", report.productsUnchanged())
                .log(
                        "Catalog import finished: categories {}/{}/{}, products {}/{}/{} (created/updated/unchanged)",
                        report.categoriesCreated(),
                        report.categoriesUpdated(),
                        report.categoriesUnchanged(),
                        report.productsCreated(),
                        report.productsUpdated(),
                        report.productsUnchanged());
        return report;
    }

    @Override
    public List<UpsertResult> upsertCategories(List<CategoryImport> categoryImports) {
        validator.validate(categoryImports, List.of());
        return writeCategories(categoryImports);
    }

    @Override
    public UpsertResult upsertProduct(ProductImport product) {
        validator.validate(List.of(), List.of(product));
        return writeProduct(product);
    }

    /**
     * Upserts categories parents first (by key depth) in one transaction; results are in input order.
     *
     * <p>Slugs may move between rows within one import (a renamed category's old slug taken by a new one, two names
     * swapped). The slug UNIQUE constraints are checked per statement and Hibernate flushes inserts before updates,
     * so every stored category whose slugs change first gets unique placeholder slugs, flushed on their own; the real
     * slugs and the inserts follow in a second flush. The validator has already proven the final state is unique.
     */
    private List<UpsertResult> writeCategories(List<CategoryImport> categoryImports) {
        if (categoryImports.isEmpty()) {
            return List.of();
        }
        return Objects.requireNonNull(transactions.execute(status -> {
            Instant now = now();
            Map<String, Category> byKey = new HashMap<>();
            categories
                    .findAllByKeyIn(
                            categoryImports.stream().map(CategoryImport::key).toList())
                    .forEach(c -> byKey.put(c.key(), c));
            boolean released = false;
            for (CategoryImport imported : categoryImports) {
                Category existing = byKey.get(imported.key());
                if (existing != null && existing.slugsChangeFor(imported.name())) {
                    existing.releaseSlugs();
                    released = true;
                }
            }
            if (released) {
                categories.flush();
            }
            Map<String, UpsertResult> results = new HashMap<>();
            List<CategoryImport> parentsFirst = categoryImports.stream()
                    .sorted(Comparator.comparingInt(CategoryImport::depth).thenComparing(CategoryImport::key))
                    .toList();
            for (CategoryImport imported : parentsFirst) {
                Category existing = byKey.get(imported.key());
                if (existing == null) {
                    String parentKey = imported.parentKey();
                    Category parent = parentKey == null ? null : byKey.get(parentKey);
                    if (parentKey != null && parent == null) {
                        throw new CatalogImportException(
                                "Parent '" + parentKey + "' of '" + imported.key() + "' not found");
                    }
                    Category created = categories.save(
                            Category.create(imported.key(), parent, imported.position(), imported.name(), now));
                    byKey.put(created.key(), created);
                    results.put(imported.key(), UpsertResult.CREATED);
                } else if (existing.update(imported.position(), imported.name(), now)) {
                    results.put(imported.key(), UpsertResult.UPDATED);
                } else {
                    results.put(imported.key(), UpsertResult.UNCHANGED);
                }
            }
            categories.flush();
            return categoryImports.stream().map(c -> results.get(c.key())).toList();
        }));
    }

    /**
     * Upserts one product in its own transaction. A create or content change is saved and flushed (bumping
     * {@code @Version}) before {@link ProductUpserted} is published, so synchronous listeners (the outbox projector)
     * see the new version; equal content writes nothing.
     */
    private UpsertResult writeProduct(ProductImport imported) {
        return Objects.requireNonNull(transactions.execute(status -> {
            Category category = categories
                    .findByKey(imported.categoryKey())
                    .orElseThrow(() -> new CatalogImportException(
                            "Unknown category '" + imported.categoryKey() + "' for product '" + imported.sku() + "'"));
            ProductContent content = ProductContent.from(imported, category.id());
            Instant now = now();
            Product existing = products.findBySku(imported.sku()).orElse(null);
            UpsertResult result;
            Product saved;
            if (existing == null) {
                saved = products.saveAndFlush(Product.create(content, now));
                result = UpsertResult.CREATED;
            } else if (existing.update(content, now)) {
                saved = products.saveAndFlush(existing);
                result = UpsertResult.UPDATED;
            } else {
                return UpsertResult.UNCHANGED;
            }
            events.publishEvent(new ProductUpserted(saved.id(), saved.persistedVersion()));
            return result;
        }));
    }

    /** Postgres stores microseconds; truncating keeps in-memory and stored timestamps identical. */
    private Instant now() {
        return clock.instant().truncatedTo(ChronoUnit.MICROS);
    }
}
