package com.ainativecommerce.commerce.catalog.internal;

import static com.ainativecommerce.commerce.catalog.internal.TestProducts.category;
import static com.ainativecommerce.commerce.catalog.internal.TestProducts.fullProduct;
import static com.ainativecommerce.commerce.catalog.internal.TestProducts.sku;
import static com.ainativecommerce.commerce.catalog.internal.TestProducts.token;
import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import com.ainativecommerce.commerce.CommerceIntegrationTest;
import com.ainativecommerce.commerce.catalog.CatalogImport;
import com.ainativecommerce.commerce.catalog.CatalogImportBatch;
import com.ainativecommerce.commerce.catalog.CatalogImportException;
import com.ainativecommerce.commerce.catalog.CategoryImport;
import com.ainativecommerce.commerce.catalog.ProductImage;
import com.ainativecommerce.commerce.catalog.ProductImport;
import com.ainativecommerce.commerce.shared.LocalizedText;
import com.ainativecommerce.commerce.shared.LocalizedTextList;
import java.util.List;
import java.util.Map;
import java.util.function.UnaryOperator;
import java.util.stream.Stream;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.Arguments;
import org.junit.jupiter.params.provider.MethodSource;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.jdbc.core.simple.JdbcClient;

/**
 * Every entry point of {@code CatalogImport}, not only the file loader, enforces the per-field rules of
 * {@code contracts/seed/catalog-import.v1.schema.json}. Otherwise a Java caller could commit an outbox payload that
 * violates the event schema (a poison event in an append-only outbox).
 */
@CommerceIntegrationTest
class ImportContractValidationIT {

    @Autowired
    CatalogImport catalogImport;

    @Autowired
    JdbcClient jdbc;

    String t;

    @BeforeEach
    void setUp() {
        t = token();
    }

    static Stream<Arguments> invalidProducts() {
        return Stream.of(
                Arguments.of(
                        "image URL is not https",
                        (UnaryOperator<ProductImport>) p ->
                                withImages(p, List.of(new ProductImage("http://insecure.example/a.jpg", null, null))),
                        "/images/0/url"),
                Arguments.of(
                        "image URL is not a URI",
                        (UnaryOperator<ProductImport>)
                                p -> withImages(p, List.of(new ProductImage("https://exa mple.com/ a b", null, null))),
                        "/images/0/url"),
                Arguments.of(
                        "attribute key is not snake_case",
                        (UnaryOperator<ProductImport>)
                                p -> withAttributes(p, Map.of("Colour-Name", LocalizedText.of("Black", "Siyah"))),
                        "/attributes"),
                Arguments.of(
                        "highlight is empty",
                        (UnaryOperator<ProductImport>) p ->
                                withHighlights(p, new LocalizedTextList(List.of("ok", ""), List.of("tamam", "tamam"))),
                        "/highlights/en/1"));
    }

    @ParameterizedTest(name = "{0}")
    @MethodSource("invalidProducts")
    void upsertProductRejectsAContractViolationAndWritesNothing(
            String description, UnaryOperator<ProductImport> breakIt, String pointer) {
        catalogImport.upsertCategories(List.of(category(t, t)));
        ProductImport invalid = breakIt.apply(fullProduct(sku(t, 1), t));

        assertThatThrownBy(() -> catalogImport.upsertProduct(invalid))
                .isInstanceOfSatisfying(
                        CatalogImportException.class,
                        e -> assertThat(e.problems())
                                .anySatisfy(
                                        p -> assertThat(p).contains(sku(t, 1)).contains(pointer)));

        assertThat(productCount(sku(t, 1))).isZero();
        assertThat(outboxRowsForSku(sku(t, 1))).isZero();
    }

    @ParameterizedTest(name = "{0}")
    @MethodSource("invalidProducts")
    void importCatalogRejectsAContractViolationBeforeAnyWrite(
            String description, UnaryOperator<ProductImport> breakIt, String pointer) {
        ProductImport invalid = breakIt.apply(fullProduct(sku(t, 1), t));

        assertThatThrownBy(() -> catalogImport.importCatalog(new CatalogImportBatch(
                        List.of(category(t, t)), List.of(fullProduct(sku(t, 2), t), invalid))))
                .isInstanceOf(CatalogImportException.class)
                .hasMessageContaining(pointer);

        assertThat(categoryCount(t)).isZero();
        assertThat(productCount(sku(t, 2))).isZero();
    }

    @Test
    void upsertCategoriesRejectsAKeyThatViolatesTheContract() {
        CategoryImport invalid = category(t + "/Bad_Key", t);

        assertThatThrownBy(() -> catalogImport.upsertCategories(List.of(category(t, t), invalid)))
                .isInstanceOfSatisfying(
                        CatalogImportException.class,
                        e -> assertThat(e.problems())
                                .anySatisfy(p ->
                                        assertThat(p).contains(invalid.key()).contains("/key")));

        assertThat(categoryCount(t)).isZero();
    }

    @Test
    void aValidProductStillPasses() {
        catalogImport.upsertCategories(List.of(category(t, t)));

        catalogImport.upsertProduct(fullProduct(sku(t, 1), t));

        assertThat(productCount(sku(t, 1))).isOne();
        assertThat(outboxRowsForSku(sku(t, 1))).isOne();
    }

    private long productCount(String sku) {
        return jdbc.sql("SELECT count(*) FROM commerce.product WHERE sku = :sku")
                .param("sku", sku)
                .query(Long.class)
                .single();
    }

    private long categoryCount(String key) {
        return jdbc.sql("SELECT count(*) FROM commerce.category WHERE key = :key")
                .param("key", key)
                .query(Long.class)
                .single();
    }

    private long outboxRowsForSku(String sku) {
        return jdbc.sql("SELECT count(*) FROM commerce.outbox_event WHERE payload ->> 'sku' = :sku")
                .param("sku", sku)
                .query(Long.class)
                .single();
    }

    private static ProductImport withImages(ProductImport p, List<ProductImage> images) {
        return new ProductImport(
                p.sku(),
                p.categoryKey(),
                p.status(),
                p.name(),
                p.description(),
                p.highlights(),
                p.brand(),
                p.attributes(),
                p.price(),
                p.stockQuantity(),
                images);
    }

    private static ProductImport withAttributes(ProductImport p, Map<String, LocalizedText> attributes) {
        return new ProductImport(
                p.sku(),
                p.categoryKey(),
                p.status(),
                p.name(),
                p.description(),
                p.highlights(),
                p.brand(),
                attributes,
                p.price(),
                p.stockQuantity(),
                p.images());
    }

    private static ProductImport withHighlights(ProductImport p, LocalizedTextList highlights) {
        return new ProductImport(
                p.sku(),
                p.categoryKey(),
                p.status(),
                p.name(),
                p.description(),
                highlights,
                p.brand(),
                p.attributes(),
                p.price(),
                p.stockQuantity(),
                p.images());
    }
}
