package com.ainativecommerce.commerce.shared;

import java.util.Objects;

/**
 * A text in both content locales (ADR-0005). Both values are always present and non-blank. Serialized as
 * {@code {"en": "...", "tr": "..."}}, the {@code LocalizedText} schema of the contracts.
 */
public record LocalizedText(String en, String tr) {

    public LocalizedText {
        Objects.requireNonNull(en, "en");
        Objects.requireNonNull(tr, "tr");
        if (en.isBlank() || tr.isBlank()) {
            throw new IllegalArgumentException("Localized text must not be blank in either locale");
        }
    }

    public static LocalizedText of(String en, String tr) {
        return new LocalizedText(en, tr);
    }
}
