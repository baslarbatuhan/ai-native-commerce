package com.ainativecommerce.commerce.catalog.internal;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import com.ainativecommerce.commerce.catalog.CatalogImportBatch;
import com.ainativecommerce.commerce.catalog.CatalogImportException;
import com.ainativecommerce.commerce.catalog.ProductImport;
import com.ainativecommerce.commerce.catalog.ProductStatus;
import com.ainativecommerce.commerce.shared.Money;
import java.nio.charset.StandardCharsets;
import org.junit.jupiter.api.Test;
import org.springframework.core.io.ByteArrayResource;
import org.springframework.core.io.ClassPathResource;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/** The import file is validated against contracts/seed/catalog-import.v1.schema.json before it is mapped. */
class CatalogImportFileReaderTest {

    private final JsonMapper json = JsonMapper.builder().build();
    private final CatalogImportFileReader reader = new CatalogImportFileReader(json);

    @Test
    void readsTheSchemasOwnExample() throws Exception {
        JsonNode schema = json.readTree(new ClassPathResource(ContractSchema.CATALOG_IMPORT_V1).getInputStream());
        byte[] example = json.writeValueAsBytes(schema.get("examples").get(0));

        CatalogImportBatch batch = reader.read(new ByteArrayResource(example, "example"));

        assertThat(batch.categories()).hasSize(2);
        assertThat(batch.categories().get(1).parentKey()).isEqualTo("home-kitchen");
        ProductImport product = batch.products().getFirst();
        assertThat(product.sku()).isEqualTo("B07KXQ9RZ4");
        assertThat(product.status()).isNull(); // defaulted to ACTIVE by the import, not by the reader
        assertThat(product.price()).isEqualTo(Money.of("1299.90", "TRY"));
        assertThat(product.attributes()).containsKey("color");
        assertThat(product.images())
                .singleElement()
                .satisfies(image -> assertThat(image.width()).isNull());
    }

    @Test
    void readsTheTestFixture() {
        CatalogImportBatch batch = reader.read(new ClassPathResource("catalog/test-catalog.json"));

        assertThat(batch.categories()).isNotEmpty();
        assertThat(batch.products()).extracting(ProductImport::status).contains(ProductStatus.INACTIVE);
    }

    @Test
    void rejectsAFileThatViolatesTheSchemaBeforeMappingIt() {
        String invalid = """
                {"formatVersion": 1,
                 "categories": [{"key": "Bad Key", "name": {"en": "X", "tr": "X"}}],
                 "products": [{"sku": "abc-1", "categoryKey": "x", "name": {"en": "A", "tr": "A"},
                               "price": {"amount": "1.5", "currency": "TRY"}, "stockQuantity": -1,
                               "images": [{"url": "http://insecure.example/a.jpg"}], "slugs": "not allowed"}]}
                """;

        assertThatThrownBy(() -> reader.read(resource(invalid)))
                .isInstanceOfSatisfying(
                        CatalogImportException.class,
                        e -> assertThat(e.problems())
                                .hasSizeGreaterThanOrEqualTo(6)
                                .anySatisfy(p -> assertThat(p).contains("/categories/0/key"))
                                .anySatisfy(p -> assertThat(p).contains("/products/0/sku"))
                                .anySatisfy(p -> assertThat(p).contains("/products/0/price/amount"))
                                .anySatisfy(p -> assertThat(p).contains("/products/0/stockQuantity"))
                                .anySatisfy(p -> assertThat(p).contains("/products/0/images/0/url"))
                                .anySatisfy(p -> assertThat(p).contains("slugs")));
    }

    @Test
    void rejectsAnUnknownFormatVersion() {
        assertThatThrownBy(() -> reader.read(resource("{\"formatVersion\": 2, \"categories\": [], \"products\": []}")))
                .isInstanceOf(CatalogImportException.class)
                .hasMessageContaining("formatVersion");
    }

    @Test
    void rejectsMalformedJson() {
        assertThatThrownBy(() -> reader.read(resource("{\"formatVersion\": ")))
                .isInstanceOf(CatalogImportException.class)
                .hasMessageContaining("Cannot read import file");
    }

    @Test
    void reportsASchemaValidFileThatCannotBeMappedAsAnImportProblem() {
        // "   " satisfies minLength: 1 in the schema, but LocalizedText rejects blank text.
        String blankName = """
                {"formatVersion": 1,
                 "categories": [{"key": "home", "name": {"en": "   ", "tr": "Ev"}}],
                 "products": []}
                """;

        assertThatThrownBy(() -> reader.read(resource(blankName)))
                .isInstanceOfSatisfying(
                        CatalogImportException.class,
                        e -> assertThat(e.problems())
                                .singleElement()
                                .satisfies(p ->
                                        assertThat(p).contains("categories").contains("blank")));
    }

    private static ByteArrayResource resource(String content) {
        return new ByteArrayResource(content.getBytes(StandardCharsets.UTF_8), "inline");
    }
}
