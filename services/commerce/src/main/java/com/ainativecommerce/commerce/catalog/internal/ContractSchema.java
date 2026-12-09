package com.ainativecommerce.commerce.catalog.internal;

import com.networknt.schema.Error;
import com.networknt.schema.Schema;
import com.networknt.schema.SchemaLocation;
import com.networknt.schema.SchemaRegistry;
import com.networknt.schema.SpecificationVersion;
import com.networknt.schema.dialect.Dialects;
import java.util.List;
import tools.jackson.databind.JsonNode;

/**
 * A JSON Schema from {@code contracts/}, which the build copies onto the classpath under {@code contracts/}
 * (ADR-0008): a standalone Draft 2020-12 schema ({@link #load}) or a schema inside the OpenAPI 3.1 document
 * ({@link #openApi}, OpenAPI 3.1 dialect, whose {@code $ref}s resolve within {@code commerce.yaml}). Format
 * assertions ({@code uri}, {@code uuid}, {@code date-time}) are enabled.
 */
final class ContractSchema {

    static final String CATALOG_IMPORT_V1 = "contracts/seed/catalog-import.v1.schema.json";
    static final String PRODUCT_UPSERTED_V1 = "contracts/events/catalog.product.upserted.v1.schema.json";
    static final String COMMERCE_API = "contracts/commerce.yaml";

    private static final SchemaRegistry REGISTRY =
            SchemaRegistry.withDefaultDialect(SpecificationVersion.DRAFT_2020_12);
    private static final SchemaRegistry OPENAPI_31_REGISTRY = SchemaRegistry.withDialect(Dialects.getOpenApi31());

    private final String path;
    private final Schema schema;

    private ContractSchema(SchemaRegistry registry, String path) {
        this.path = path;
        this.schema = registry.getSchema(SchemaLocation.of("classpath:" + path));
        this.schema.initializeValidators();
    }

    static ContractSchema load(String classpathLocation) {
        return new ContractSchema(REGISTRY, classpathLocation);
    }

    /**
     * The schema at {@code jsonPointer} inside an OpenAPI 3.1 document, e.g.
     * {@code openApi(COMMERCE_API, "/components/schemas/ProductPage")}. Pointer segments are escaped per RFC 6901
     * ({@code ~1} for {@code /}).
     */
    static ContractSchema openApi(String documentLocation, String jsonPointer) {
        if (!jsonPointer.startsWith("/")) {
            throw new IllegalArgumentException("JSON pointer must start with '/': " + jsonPointer);
        }
        return new ContractSchema(OPENAPI_31_REGISTRY, documentLocation + "#" + jsonPointer);
    }

    /** Validation problems as {@code <instance location>: <message>}; empty when the instance is valid. */
    List<String> validate(JsonNode instance) {
        List<Error> errors = schema.validate(
                instance,
                executionContext -> executionContext.executionConfig(config -> config.formatAssertionsEnabled(true)));
        return errors.stream().map(Error::toString).toList();
    }

    @Override
    public String toString() {
        return path;
    }
}
