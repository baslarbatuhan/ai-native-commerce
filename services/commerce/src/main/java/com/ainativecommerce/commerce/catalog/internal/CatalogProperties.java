package com.ainativecommerce.commerce.catalog.internal;

import java.util.Currency;
import org.jspecify.annotations.Nullable;
import org.springframework.boot.context.properties.ConfigurationProperties;
import org.springframework.boot.context.properties.bind.DefaultValue;
import org.springframework.boot.context.properties.bind.Name;

/**
 * {@code anc.catalog.*} settings.
 *
 * @param currency the catalog base currency (ADR-0006); the importer rejects any other currency
 * @param importSettings {@code anc.catalog.import.*}
 */
@ConfigurationProperties("anc.catalog")
record CatalogProperties(
        @DefaultValue("TRY") Currency currency,
        @Name("import") @DefaultValue Import importSettings) {

    /**
     * @param location Spring resource location of an import file ({@code contracts/seed/catalog-import.v1}) loaded
     *     at startup, e.g. {@code classpath:catalog/sample-catalog.json}; no import when unset or blank
     */
    record Import(@Nullable String location) {}
}
