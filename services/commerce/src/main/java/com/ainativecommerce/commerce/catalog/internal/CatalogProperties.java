package com.ainativecommerce.commerce.catalog.internal;

import java.util.Currency;
import org.jspecify.annotations.Nullable;
import org.springframework.boot.context.properties.ConfigurationProperties;
import org.springframework.boot.context.properties.bind.DefaultValue;
import org.springframework.boot.context.properties.bind.Name;
import org.springframework.util.StringUtils;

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
     * @param exitAfterImport one-shot mode (the {@code seed} profile, ADR-0010): close the application once the
     *     startup import has completed, so the JVM exits 0. It never exits without an import: {@code true} with a
     *     blank or missing {@code location} fails startup.
     */
    record Import(
            @Nullable String location,
            @DefaultValue("false") boolean exitAfterImport) {

        static final String EXIT_WITHOUT_LOCATION =
                "anc.catalog.import.exit-after-import requires anc.catalog.import.location (the file to import),"
                        + " but it is blank or missing";

        Import {
            if (exitAfterImport && !StringUtils.hasText(location)) {
                throw new IllegalArgumentException(EXIT_WITHOUT_LOCATION);
            }
        }
    }
}
