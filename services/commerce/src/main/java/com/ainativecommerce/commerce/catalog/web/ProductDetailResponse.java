package com.ainativecommerce.commerce.catalog.web;

import com.ainativecommerce.commerce.catalog.ProductImage;
import com.ainativecommerce.commerce.catalog.internal.Product;
import com.ainativecommerce.commerce.catalog.internal.ProductDetails;
import com.ainativecommerce.commerce.shared.LocalizedText;
import com.ainativecommerce.commerce.shared.LocalizedTextList;
import com.ainativecommerce.commerce.shared.Money;
import com.fasterxml.jackson.annotation.JsonInclude;
import java.time.Instant;
import java.util.List;
import java.util.Map;
import java.util.SortedMap;
import java.util.TreeMap;
import java.util.UUID;
import org.jspecify.annotations.Nullable;

/**
 * {@code ProductDetail} of {@code contracts/commerce.yaml}: the {@code ProductSummary} members plus the detail
 * members. {@code brand}, {@code primaryImage} and {@code description} are omitted when absent; attributes are
 * sorted by key so the representation is stable.
 */
@JsonInclude(JsonInclude.Include.NON_NULL)
record ProductDetailResponse(
        UUID id,
        String sku,
        LocalizedText slug,
        LocalizedText name,
        @Nullable String brand,
        Money price,
        boolean inStock,
        @Nullable ProductImage primaryImage,
        CategoryRefResponse category,
        @Nullable LocalizedText description,
        LocalizedTextList highlights,
        SortedMap<String, LocalizedText> attributes,
        int stockQuantity,
        List<ProductImage> images,
        List<CategoryRefResponse> categoryPath,
        Instant createdAt,
        Instant updatedAt) {

    static ProductDetailResponse of(ProductDetails details) {
        Product product = details.product();
        ProductSummaryResponse summary = ProductSummaryResponse.of(product, details.category());
        Map<String, LocalizedText> attributes = product.attributes();
        return new ProductDetailResponse(
                summary.id(),
                summary.sku(),
                summary.slug(),
                summary.name(),
                summary.brand(),
                summary.price(),
                summary.inStock(),
                summary.primaryImage(),
                summary.category(),
                product.description(),
                product.highlights(),
                new TreeMap<>(attributes),
                product.stockQuantity(),
                product.images(),
                details.categoryPath().stream().map(CategoryRefResponse::of).toList(),
                product.createdAt(),
                product.updatedAt());
    }
}
