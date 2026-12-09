package com.ainativecommerce.commerce.catalog;

import com.fasterxml.jackson.annotation.JsonInclude;
import java.util.Objects;
import org.jspecify.annotations.Nullable;

/** A product image: an absolute HTTPS URL, with its pixel size when known. The first image is the primary one. */
@JsonInclude(JsonInclude.Include.NON_NULL)
public record ProductImage(
        String url, @Nullable Integer width, @Nullable Integer height) {

    public ProductImage {
        Objects.requireNonNull(url, "url");
    }
}
