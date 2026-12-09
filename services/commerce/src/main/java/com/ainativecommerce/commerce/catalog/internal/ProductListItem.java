package com.ainativecommerce.commerce.catalog.internal;

import java.util.Objects;

/** An active product of a list page with its category (read model of {@link CatalogQueries}). */
public record ProductListItem(Product product, Category category) {

    public ProductListItem {
        Objects.requireNonNull(product, "product");
        Objects.requireNonNull(category, "category");
    }
}
