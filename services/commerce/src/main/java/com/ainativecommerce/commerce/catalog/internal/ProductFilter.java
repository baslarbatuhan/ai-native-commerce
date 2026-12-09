package com.ainativecommerce.commerce.catalog.internal;

import java.math.BigDecimal;
import java.util.UUID;
import org.jspecify.annotations.Nullable;

/**
 * Filters of the product list; they combine with AND, and a {@code null} member does not filter.
 *
 * @param categoryId the category or any of its descendants
 * @param minPrice inclusive lower bound, in the catalog base currency
 * @param maxPrice inclusive upper bound, in the catalog base currency
 */
public record ProductFilter(
        @Nullable UUID categoryId,
        @Nullable BigDecimal minPrice,
        @Nullable BigDecimal maxPrice) {

    public ProductFilter {
        if (minPrice != null && maxPrice != null && minPrice.compareTo(maxPrice) > 0) {
            throw new IllegalArgumentException("minPrice must not be greater than maxPrice");
        }
    }

    public static ProductFilter none() {
        return new ProductFilter(null, null, null);
    }
}
