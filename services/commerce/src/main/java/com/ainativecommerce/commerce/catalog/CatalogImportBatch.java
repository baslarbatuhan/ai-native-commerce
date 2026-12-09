package com.ainativecommerce.commerce.catalog;

import java.util.List;

/** A set of categories and products to import together (the content of one import file). */
public record CatalogImportBatch(List<CategoryImport> categories, List<ProductImport> products) {

    public CatalogImportBatch {
        categories = categories == null ? List.of() : List.copyOf(categories);
        products = products == null ? List.of() : List.copyOf(products);
    }
}
