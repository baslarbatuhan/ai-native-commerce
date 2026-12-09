package com.ainativecommerce.commerce.catalog.internal;

import java.util.List;
import java.util.Objects;

/**
 * A category with its children (read model of {@link CatalogQueries}).
 *
 * @param productCount active products in this category and all of its descendants
 * @param children the child categories, ordered by position (then key)
 */
public record CategoryTreeNode(Category category, int productCount, List<CategoryTreeNode> children) {

    public CategoryTreeNode {
        Objects.requireNonNull(category, "category");
        if (productCount < 0) {
            throw new IllegalArgumentException("productCount must not be negative");
        }
        children = List.copyOf(children);
    }
}
