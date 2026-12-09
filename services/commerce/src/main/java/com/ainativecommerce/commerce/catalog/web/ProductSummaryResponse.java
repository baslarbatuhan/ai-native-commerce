package com.ainativecommerce.commerce.catalog.web;

import com.ainativecommerce.commerce.catalog.ProductImage;
import com.ainativecommerce.commerce.catalog.internal.Category;
import com.ainativecommerce.commerce.catalog.internal.Product;
import com.ainativecommerce.commerce.shared.LocalizedText;
import com.ainativecommerce.commerce.shared.Money;
import com.fasterxml.jackson.annotation.JsonInclude;
import java.util.UUID;
import org.jspecify.annotations.Nullable;

/** {@code ProductSummary} of {@code contracts/commerce.yaml}. {@code brand} and {@code primaryImage} are omitted when absent. */
@JsonInclude(JsonInclude.Include.NON_NULL)
record ProductSummaryResponse(
        UUID id,
        String sku,
        LocalizedText slug,
        LocalizedText name,
        @Nullable String brand,
        Money price,
        boolean inStock,
        @Nullable ProductImage primaryImage,
        CategoryRefResponse category) {

    static ProductSummaryResponse of(Product product, Category category) {
        return new ProductSummaryResponse(
                product.id(),
                product.sku(),
                product.slug(),
                product.name(),
                product.brand(),
                product.price(),
                product.stockQuantity() > 0,
                product.images().isEmpty() ? null : product.images().getFirst(),
                CategoryRefResponse.of(category));
    }
}
