package com.ainativecommerce.commerce.catalog.internal;

import com.ainativecommerce.commerce.catalog.ProductImage;
import com.ainativecommerce.commerce.catalog.ProductImport;
import com.ainativecommerce.commerce.catalog.ProductStatus;
import com.ainativecommerce.commerce.shared.LocalizedText;
import com.ainativecommerce.commerce.shared.LocalizedTextList;
import com.ainativecommerce.commerce.shared.Money;
import java.util.Collections;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.TreeMap;
import java.util.UUID;
import org.jspecify.annotations.Nullable;

/**
 * The normalized, comparable content of a product: everything an import sets, with the category resolved to its id.
 * Change detection is {@code stored.content().equals(incoming)}: equal content means no write, no version bump and
 * no event. Slugs are derived from {@code name} and {@code sku}, so they are covered by those fields.
 *
 * <p>Normalization: a missing status is {@code ACTIVE}; missing highlights, attributes and images are empty;
 * attributes are compared as a map (key order is irrelevant); the price has the currency's scale ({@link Money}).
 */
record ProductContent(
        String sku,
        ProductStatus status,
        UUID categoryId,
        LocalizedText name,
        @Nullable LocalizedText description,
        LocalizedTextList highlights,
        @Nullable String brand,
        Map<String, LocalizedText> attributes,
        Money price,
        int stockQuantity,
        List<ProductImage> images) {

    ProductContent {
        Objects.requireNonNull(sku, "sku");
        Objects.requireNonNull(categoryId, "categoryId");
        Objects.requireNonNull(name, "name");
        Objects.requireNonNull(price, "price");
        status = status == null ? ProductStatus.ACTIVE : status;
        highlights = highlights == null ? LocalizedTextList.empty() : highlights;
        attributes = attributes == null ? Map.of() : Collections.unmodifiableMap(new TreeMap<>(attributes));
        images = images == null ? List.of() : List.copyOf(images);
    }

    static ProductContent from(ProductImport product, UUID categoryId) {
        return new ProductContent(
                product.sku(),
                product.status(),
                categoryId,
                product.name(),
                product.description(),
                product.highlights(),
                product.brand(),
                product.attributes(),
                product.price(),
                product.stockQuantity(),
                product.images());
    }
}
