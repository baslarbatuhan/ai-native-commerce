package com.ainativecommerce.commerce.catalog;

import com.ainativecommerce.commerce.shared.LocalizedText;
import com.ainativecommerce.commerce.shared.LocalizedTextList;
import com.ainativecommerce.commerce.shared.Money;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import org.jspecify.annotations.Nullable;

/**
 * A product to upsert, keyed by {@code sku} (uppercase alphanumeric, no hyphens). Optional members may be
 * {@code null}: {@code status} defaults to {@code ACTIVE}, and missing highlights, attributes and images are empty.
 */
public record ProductImport(
        String sku,
        String categoryKey,
        @Nullable ProductStatus status,
        LocalizedText name,
        @Nullable LocalizedText description,
        @Nullable LocalizedTextList highlights,
        @Nullable String brand,
        @Nullable Map<String, LocalizedText> attributes,
        Money price,
        int stockQuantity,
        @Nullable List<ProductImage> images) {

    public ProductImport {
        Objects.requireNonNull(sku, "sku");
        Objects.requireNonNull(categoryKey, "categoryKey");
        Objects.requireNonNull(name, "name");
        Objects.requireNonNull(price, "price");
        if (stockQuantity < 0) {
            throw new IllegalArgumentException("stockQuantity must be >= 0");
        }
    }
}
