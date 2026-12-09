package com.ainativecommerce.commerce.catalog;

import java.util.Objects;
import java.util.UUID;

/**
 * Published (synchronously, inside the writing transaction) whenever a product is created or its content changes.
 * {@code version} is the product's version after the change.
 */
public record ProductUpserted(UUID productId, long version) {

    public ProductUpserted {
        Objects.requireNonNull(productId, "productId");
    }
}
