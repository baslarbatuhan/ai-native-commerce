package com.ainativecommerce.commerce.catalog.internal;

import com.ainativecommerce.commerce.catalog.ProductImage;
import com.ainativecommerce.commerce.catalog.ProductStatus;
import com.ainativecommerce.commerce.shared.LocalizedText;
import com.ainativecommerce.commerce.shared.LocalizedTextList;
import com.ainativecommerce.commerce.shared.Money;
import com.fasterxml.jackson.annotation.JsonInclude;
import java.time.Instant;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import org.jspecify.annotations.Nullable;

/**
 * Payload of {@code catalog.product.upserted}, schema version 1
 * ({@code contracts/events/catalog.product.upserted.v1.schema.json}): a full snapshot of the product. Optional
 * members ({@code description}, {@code brand}) are omitted when absent, never {@code null}.
 */
@JsonInclude(JsonInclude.Include.NON_NULL)
record ProductUpsertedPayloadV1(
        UUID productId,
        String sku,
        long version,
        ProductStatus status,
        UUID categoryId,
        List<UUID> categoryPath,
        LocalizedText slug,
        LocalizedText name,
        @Nullable LocalizedText description,
        LocalizedTextList highlights,
        @Nullable String brand,
        Map<String, LocalizedText> attributes,
        Money price,
        int stockQuantity,
        List<ProductImage> images,
        Instant createdAt,
        Instant updatedAt) {

    static final String AGGREGATE_TYPE = "product";
    static final String EVENT_TYPE = "catalog.product.upserted";
    static final int SCHEMA_VERSION = 1;

    static ProductUpsertedPayloadV1 of(Product product, Category category) {
        if (!product.categoryId().equals(category.id())) {
            throw new IllegalArgumentException("Category " + category.id() + " is not the product's category");
        }
        return new ProductUpsertedPayloadV1(
                product.id(),
                product.sku(),
                product.persistedVersion(),
                product.status(),
                category.id(),
                category.path(),
                product.slug(),
                product.name(),
                product.description(),
                product.highlights(),
                product.brand(),
                product.content().attributes(),
                product.price(),
                product.stockQuantity(),
                product.images(),
                product.createdAt(),
                product.updatedAt());
    }
}
