package com.ainativecommerce.commerce.catalog.internal;

import java.util.List;
import java.util.Objects;

/**
 * An active product with its category path (read model of {@link CatalogQueries}).
 *
 * @param categoryPath the categories from the root to the product's category (inclusive), never empty
 */
public record ProductDetails(Product product, List<Category> categoryPath) {

    public ProductDetails {
        Objects.requireNonNull(product, "product");
        categoryPath = List.copyOf(categoryPath);
        if (categoryPath.isEmpty() || !categoryPath.getLast().id().equals(product.categoryId())) {
            throw new IllegalArgumentException("categoryPath must end with the product's category");
        }
    }

    /** The product's own category (the last element of {@link #categoryPath()}). */
    public Category category() {
        return categoryPath.getLast();
    }
}
