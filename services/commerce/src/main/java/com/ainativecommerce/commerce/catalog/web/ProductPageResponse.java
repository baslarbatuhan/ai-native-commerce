package com.ainativecommerce.commerce.catalog.web;

import com.ainativecommerce.commerce.catalog.internal.ProductListItem;
import java.util.List;
import org.springframework.data.domain.Page;

/** {@code ProductPage} of {@code contracts/commerce.yaml}. */
record ProductPageResponse(List<ProductSummaryResponse> content, PageMetadata page) {

    /** {@code PageMetadata}: identical on every paged collection. */
    record PageMetadata(int number, int size, long totalElements, int totalPages) {}

    static ProductPageResponse of(Page<ProductListItem> page) {
        return new ProductPageResponse(
                page.getContent().stream()
                        .map(item -> ProductSummaryResponse.of(item.product(), item.category()))
                        .toList(),
                new PageMetadata(page.getNumber(), page.getSize(), page.getTotalElements(), page.getTotalPages()));
    }
}
