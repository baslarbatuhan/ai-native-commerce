package com.ainativecommerce.commerce.catalog.web;

import com.ainativecommerce.commerce.catalog.internal.Category;
import com.ainativecommerce.commerce.shared.LocalizedText;
import java.util.UUID;

/** {@code CategoryRef} of {@code contracts/commerce.yaml}. */
record CategoryRefResponse(UUID id, LocalizedText slug, LocalizedText name) {

    static CategoryRefResponse of(Category category) {
        return new CategoryRefResponse(category.id(), category.slug(), category.name());
    }
}
