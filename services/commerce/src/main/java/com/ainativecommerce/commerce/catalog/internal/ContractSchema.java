package com.ainativecommerce.commerce.catalog.internal;

import com.networknt.schema.Error;
import com.networknt.schema.Schema;
import com.networknt.schema.SchemaLocation;
import com.networknt.schema.SchemaRegistry;
import com.networknt.schema.SpecificationVersion;
import java.util.List;
import tools.jackson.databind.JsonNode;

/**
 * A JSON Schema (Draft 2020-12) from {@code contracts/}, which the build copies onto the classpath under
 * {@code contracts/} (ADR-0008). Format assertions ({@code uri}, {@code uuid}, {@code date-time}) are enabled.
 */
final class ContractSchema {

    static final String CATALOG_IMPORT_V1 = "contracts/seed/catalog-import.v1.schema.json";
    static final String PRODUCT_UPSERTED_V1 = "contracts/events/catalog.product.upserted.v1.schema.json";

    private static final SchemaRegistry REGISTRY =
            SchemaRegistry.withDefaultDialect(SpecificationVersion.DRAFT_2020_12);

    private final String path;
    private final Schema schema;

    private ContractSchema(String path) {
        this.path = path;
        this.schema = REGISTRY.getSchema(SchemaLocation.of("classpath:" + path));
        this.schema.initializeValidators();
    }

    static ContractSchema load(String classpathLocation) {
        return new ContractSchema(classpathLocation);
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
