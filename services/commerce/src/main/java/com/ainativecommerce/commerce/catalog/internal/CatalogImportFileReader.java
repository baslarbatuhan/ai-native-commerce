package com.ainativecommerce.commerce.catalog.internal;

import com.ainativecommerce.commerce.catalog.CatalogImportBatch;
import com.ainativecommerce.commerce.catalog.CatalogImportException;
import com.ainativecommerce.commerce.catalog.CategoryImport;
import com.ainativecommerce.commerce.catalog.ProductImport;
import java.io.IOException;
import java.io.InputStream;
import java.util.ArrayList;
import java.util.List;
import java.util.Objects;
import org.springframework.core.io.Resource;
import tools.jackson.core.JacksonException;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/**
 * Reads an import file in the {@code contracts/seed/catalog-import.v1.schema.json} format. The whole file is
 * validated against the schema before it is mapped, so a malformed file never reaches {@code CatalogImport}.
 */
class CatalogImportFileReader {

    private static final int MAX_REPORTED_PROBLEMS = 50;

    private final JsonMapper jsonMapper;
    private final ContractSchema schema;

    CatalogImportFileReader(JsonMapper jsonMapper) {
        this.jsonMapper = jsonMapper;
        this.schema = ContractSchema.load(ContractSchema.CATALOG_IMPORT_V1);
    }

    CatalogImportBatch read(Resource resource) {
        JsonNode document;
        try (InputStream in = resource.getInputStream()) {
            document = jsonMapper.readTree(in);
        } catch (IOException | JacksonException e) {
            throw new CatalogImportException(
                    "Cannot read import file " + resource.getDescription() + ": " + e.getMessage());
        }
        List<String> problems = schema.validate(document);
        if (!problems.isEmpty()) {
            List<String> reported =
                    new ArrayList<>(problems.subList(0, Math.min(problems.size(), MAX_REPORTED_PROBLEMS)));
            if (problems.size() > MAX_REPORTED_PROBLEMS) {
                reported.add("... and " + (problems.size() - MAX_REPORTED_PROBLEMS) + " more");
            }
            String source = Objects.requireNonNullElse(resource.getFilename(), resource.getDescription());
            reported.replaceAll(p -> source + " " + p);
            throw new CatalogImportException(reported);
        }
        // A schema-valid file can still be rejected by the value types (e.g. a whitespace-only name passes
        // minLength: 1 but not LocalizedText); report that as an import problem, not a raw Jackson exception.
        ImportFileV1 file;
        try {
            file = jsonMapper.treeToValue(document, ImportFileV1.class);
        } catch (JacksonException e) {
            String source = Objects.requireNonNullElse(resource.getFilename(), resource.getDescription());
            throw new CatalogImportException(source + " cannot be mapped: " + e.getMessage());
        }
        return new CatalogImportBatch(file.categories(), file.products());
    }

    /** The file format, version 1. Shapes match the import commands, so they are read directly. */
    record ImportFileV1(int formatVersion, List<CategoryImport> categories, List<ProductImport> products) {}
}
