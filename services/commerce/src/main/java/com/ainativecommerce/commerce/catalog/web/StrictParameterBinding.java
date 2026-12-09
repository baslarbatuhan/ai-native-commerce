package com.ainativecommerce.commerce.catalog.web;

import com.ainativecommerce.commerce.catalog.internal.ProductSort;
import java.beans.PropertyEditorSupport;
import java.util.UUID;
import java.util.regex.Pattern;
import org.springframework.web.bind.WebDataBinder;
import org.springframework.web.bind.annotation.ControllerAdvice;
import org.springframework.web.bind.annotation.InitBinder;

/**
 * Strict conversion of request parameters to the contract's formats. A value that fails becomes a validation-error
 * problem with an {@code errors[]} entry for the parameter ({@link ProblemDetailsAdvice}).
 *
 * <p>These are custom property editors on purpose, not {@code Converter}s: when a {@code ConversionService} converter
 * fails, Spring's {@code TypeConverterDelegate} falls back to the default editors, which would accept
 * {@code 1-2-3-4-5} and {@code ""} as UUIDs and the constant name {@code PRICE_ASC} as a sort. A custom editor is
 * used instead of the conversion service, with no fallback.
 */
@ControllerAdvice
class StrictParameterBinding {

    @InitBinder
    void strictParameters(WebDataBinder binder) {
        binder.registerCustomEditor(UUID.class, new UuidEditor());
        binder.registerCustomEditor(ProductSort.class, new ProductSortEditor());
    }

    /**
     * {@code format: uuid}: the canonical 8-4-4-4-12 hex form only. {@link UUID#fromString(String)} alone also accepts
     * short groups such as {@code 1-2-3-4-5}.
     */
    static final class UuidEditor extends PropertyEditorSupport {

        private static final Pattern UUID_FORMAT =
                Pattern.compile("^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$");

        @Override
        public void setAsText(String text) {
            if (text == null || !UUID_FORMAT.matcher(text).matches()) {
                throw new IllegalArgumentException("Not a UUID: " + text);
            }
            setValue(UUID.fromString(text));
        }
    }

    /** {@code sort}: the exact, case-sensitive contract values ({@code price_asc}, not {@code PRICE_ASC}). */
    static final class ProductSortEditor extends PropertyEditorSupport {

        @Override
        public void setAsText(String text) {
            setValue(ProductSort.fromParameterValue(text)
                    .orElseThrow(() -> new IllegalArgumentException("Unknown sort: " + text)));
        }
    }
}
