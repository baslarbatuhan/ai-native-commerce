package com.ainativecommerce.commerce.catalog.internal;

import static com.ainativecommerce.commerce.catalog.internal.TestProducts.category;
import static com.ainativecommerce.commerce.catalog.internal.TestProducts.fullProduct;
import static com.ainativecommerce.commerce.catalog.internal.TestProducts.minimalProduct;
import static com.ainativecommerce.commerce.catalog.internal.TestProducts.sku;
import static com.ainativecommerce.commerce.catalog.internal.TestProducts.token;
import static com.ainativecommerce.commerce.catalog.internal.TestProducts.withCategory;
import static com.ainativecommerce.commerce.catalog.internal.TestProducts.withStock;
import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import com.ainativecommerce.commerce.CommerceIntegrationTest;
import com.ainativecommerce.commerce.catalog.CatalogEventsView;
import com.ainativecommerce.commerce.catalog.CatalogEventsView.EventRow;
import com.ainativecommerce.commerce.catalog.CatalogImport;
import com.ainativecommerce.commerce.catalog.CatalogImportBatch;
import com.ainativecommerce.commerce.catalog.CatalogImportException;
import com.ainativecommerce.commerce.catalog.CategoryImport;
import com.ainativecommerce.commerce.catalog.ImportReport;
import com.ainativecommerce.commerce.catalog.ProductImport;
import com.ainativecommerce.commerce.catalog.ProductUpserted;
import com.ainativecommerce.commerce.catalog.UpsertResult;
import com.ainativecommerce.commerce.shared.LocalizedText;
import com.ainativecommerce.commerce.shared.Money;
import io.micrometer.observation.Observation;
import io.micrometer.observation.ObservationRegistry;
import io.micrometer.tracing.Tracer;
import java.util.List;
import java.util.UUID;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicReference;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.TestConfiguration;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Import;
import org.springframework.context.event.EventListener;
import org.springframework.core.Ordered;
import org.springframework.core.annotation.Order;
import org.springframework.jdbc.core.simple.JdbcClient;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/** The write path end to end against Postgres: rows, outbox events read through the consumer view, and the checks. */
@CommerceIntegrationTest
@Import(CatalogImportIT.FailureInjection.class)
class CatalogImportIT {

    private static final ContractSchema PAYLOAD_SCHEMA = ContractSchema.load(ContractSchema.PRODUCT_UPSERTED_V1);

    @Autowired
    CatalogImport catalogImport;

    @Autowired
    ProductRepository products;

    @Autowired
    JdbcClient jdbc;

    @Autowired
    JsonMapper json;

    @Autowired
    ObservationRegistry observations;

    @Autowired
    Tracer tracer;

    @Autowired
    FailAfterOutboxAppend failAfterOutboxAppend;

    CatalogEventsView view;
    String t;

    @BeforeEach
    void setUp() {
        view = new CatalogEventsView(jdbc, json);
        t = token();
    }

    private ImportReport importBatch(List<CategoryImport> categories, List<ProductImport> productImports) {
        return catalogImport.importCatalog(new CatalogImportBatch(categories, productImports));
    }

    private UUID productId(String sku) {
        UUID id = view.productId(sku);
        assertThat(id).as("product %s exists", sku).isNotNull();
        return id;
    }

    @Test
    void createWritesExactlyOneProductEventReadableThroughTheView() {
        String leaf = t + "/cookware";
        importBatch(List.of(category(t, t), category(leaf, t)), List.of(fullProduct(sku(t, 1), leaf)));

        UUID id = productId(sku(t, 1));
        assertThat(view.backingRowCount(id)).isEqualTo(1);
        assertThat(view.anyRowCount(id)).isEqualTo(1);
        EventRow row = view.forProduct(id).getFirst();
        assertThat(row.eventType()).isEqualTo("catalog.product.upserted");
        assertThat(row.schemaVersion()).isEqualTo(1);
        assertThat(row.aggregateId()).isEqualTo(id);
        assertThat(row.eventId().version()).isEqualTo(7);
        assertThat(row.occurredAt()).isNotNull();
        // datasource-micrometer's JDBC connection observation is itself a span, so every write has a traceparent.
        assertThat(row.traceParent()).matches("00-[0-9a-f]{32}-[0-9a-f]{16}-01");

        JsonNode payload = row.payload();
        assertThat(PAYLOAD_SCHEMA.validate(payload)).isEmpty();
        assertThat(payload.get("productId").asString()).isEqualTo(id.toString());
        assertThat(payload.get("version").asLong()).isZero();
        assertThat(payload.get("categoryId").asString()).isEqualTo(String.valueOf(view.categoryId(leaf)));
        assertThat(payload.get("categoryPath").values())
                .extracting(JsonNode::asString)
                .containsExactly(String.valueOf(view.categoryId(t)), String.valueOf(view.categoryId(leaf)));
        assertThat(payload.get("price").get("amount").asString()).isEqualTo("1299.90");
        assertThat(payload.get("attributes").get("material").get("tr").asString())
                .isEqualTo("Alüminyum");
    }

    @Test
    void storedJsonAndArrayColumnsRoundTrip() {
        ProductImport full = fullProduct(sku(t, 1), t);
        importBatch(List.of(category(t, t)), List.of(full));

        Product stored = products.findBySku(sku(t, 1)).orElseThrow();
        assertThat(stored.attributes()).isEqualTo(full.attributes());
        assertThat(stored.images()).isEqualTo(full.images());
        assertThat(stored.highlights()).isEqualTo(full.highlights());
        assertThat(stored.price()).isEqualTo(full.price());
        assertThat(stored.description()).isEqualTo(full.description());
    }

    @Test
    void traceParentIsSetWhenTheWriteRunsInsideAnObservation() {
        AtomicReference<String> traceId = new AtomicReference<>();
        Observation.createNotStarted("test.import", observations).observe(() -> {
            traceId.set(tracer.currentSpan().context().traceId());
            importBatch(List.of(category(t, t)), List.of(minimalProduct(sku(t, 1), t)));
        });

        EventRow row = view.forProduct(productId(sku(t, 1))).getFirst();
        assertThat(traceId.get()).matches("[0-9a-f]{32}");
        assertThat(row.traceParent()).matches("00-" + traceId.get() + "-[0-9a-f]{16}-01");
    }

    @Test
    void reimportWritesNoNewOutboxRows() {
        List<CategoryImport> categories = List.of(category(t, t), category(t + "/sub", t));
        List<ProductImport> productImports = List.of(fullProduct(sku(t, 1), t + "/sub"), minimalProduct(sku(t, 2), t));
        assertThat(importBatch(categories, productImports)).isEqualTo(new ImportReport(2, 0, 0, 2, 0, 0));

        assertThat(importBatch(categories, productImports)).isEqualTo(new ImportReport(0, 0, 2, 0, 0, 2));

        for (int n = 1; n <= 2; n++) {
            UUID id = productId(sku(t, n));
            assertThat(view.backingRowCount(id)).isEqualTo(1);
            assertThat(products.findById(id).orElseThrow().version()).isZero();
        }
    }

    @Test
    void stockOnlyChangeBumpsTheVersionAndWritesOneEvent() {
        ProductImport product = fullProduct(sku(t, 1), t);
        importBatch(List.of(category(t, t)), List.of(product));

        assertThat(catalogImport.upsertProduct(withStock(product, 0))).isEqualTo(UpsertResult.UPDATED);

        List<EventRow> rows = view.forProduct(productId(sku(t, 1)));
        assertThat(rows).hasSize(2);
        JsonNode latest = rows.getLast().payload();
        assertThat(latest.get("version").asLong()).isEqualTo(1);
        assertThat(latest.get("stockQuantity").asInt()).isZero();
        assertThat(PAYLOAD_SCHEMA.validate(latest)).isEmpty();
    }

    @Test
    void aFailureAfterTheOutboxAppendRollsBackTheProductAndTheOutboxRow() {
        catalogImport.upsertCategories(List.of(category(t, t)));
        failAfterOutboxAppend.arm();

        assertThatThrownBy(() -> catalogImport.upsertProduct(fullProduct(sku(t, 1), t)))
                .isInstanceOf(IllegalStateException.class)
                .hasMessageContaining("Simulated failure");

        UUID attempted = failAfterOutboxAppend.productId.get();
        assertThat(failAfterOutboxAppend.rowsSeenInTransaction.get())
                .as("the outbox row had been appended before the failure")
                .isEqualTo(1);
        assertThat(view.productId(sku(t, 1))).isNull();
        assertThat(view.anyRowCount(attempted)).isZero();
    }

    @Test
    void aFailedUpdateKeepsTheStoredVersionAndEvents() {
        ProductImport product = fullProduct(sku(t, 1), t);
        importBatch(List.of(category(t, t)), List.of(product));
        UUID id = productId(sku(t, 1));
        failAfterOutboxAppend.arm();

        assertThatThrownBy(() -> catalogImport.upsertProduct(withStock(product, 1)))
                .isInstanceOf(IllegalStateException.class);

        Product stored = products.findById(id).orElseThrow();
        assertThat(stored.version()).isZero();
        assertThat(stored.stockQuantity()).isEqualTo(42);
        assertThat(view.backingRowCount(id)).isEqualTo(1);
    }

    @Test
    void categorySlugCollisionWithAStoredCategoryFailsBeforeAnyWrite() {
        // A "move" of t-old/x to t-new/x with an unchanged name collides with the stored row (ADR-0005).
        CategoryImport stored = category(t + "-old/x", "Moved " + t, "Taşınan " + t);
        importBatch(List.of(category(t + "-old", t), stored), List.of());

        CategoryImport moved = category(t + "-new/x", "Moved " + t, "Taşınan " + t);
        assertThatThrownBy(() -> importBatch(
                        List.of(category(t + "-new", t), moved), List.of(minimalProduct(sku(t, 1), moved.key()))))
                .isInstanceOfSatisfying(
                        CatalogImportException.class,
                        e -> assertThat(e.problems())
                                .anySatisfy(p -> assertThat(p)
                                        .contains("moved-" + t)
                                        .contains(stored.key())
                                        .contains(moved.key())));

        assertThat(view.categoryId(t + "-new")).isNull();
        assertThat(view.categoryId(moved.key())).isNull();
        assertThat(view.productId(sku(t, 1))).isNull();
    }

    @Test
    void storedRowWithTheSameKeyDoesNotCollideWithItself() {
        List<CategoryImport> categories = List.of(category(t, t));
        importBatch(categories, List.of());

        assertThat(importBatch(categories, List.of()).categoriesUnchanged()).isEqualTo(1);
    }

    @Test
    void categorySlugCollisionWithinTheBatchFailsBeforeAnyWrite() {
        // Different categories whose names slugify alike, across locales: "Ev Ürünleri" (tr) vs "Ev Urunleri" (en).
        CategoryImport a = category(t + "-a", "Ev Urunleri " + t, "Birinci " + t);
        CategoryImport b = category(t + "-b", "Second " + t, "Ev Ürünleri " + t);

        assertThatThrownBy(() -> importBatch(List.of(a, b), List.of()))
                .isInstanceOf(CatalogImportException.class)
                .hasMessageContaining("ev-urunleri-" + t);
        assertThat(view.categoryId(a.key())).isNull();
        assertThat(view.categoryId(b.key())).isNull();
    }

    @Test
    void aCategoryMayUseTheSameSlugInBothLocales() {
        CategoryImport same = category(t, "Bluetooth " + t, "Bluetooth " + t);

        assertThat(importBatch(List.of(same), List.of()).categoriesCreated()).isEqualTo(1);
    }

    @Test
    void productMayReferToACategoryAlreadyInTheDatabase() {
        importBatch(List.of(category(t, t)), List.of());

        ImportReport report = importBatch(List.of(), List.of(minimalProduct(sku(t, 1), t)));

        assertThat(report.productsCreated()).isEqualTo(1);
    }

    @Test
    void unknownCategoryKeyFailsBeforeAnyWrite() {
        assertThatThrownBy(() -> importBatch(
                        List.of(category(t, t)),
                        List.of(minimalProduct(sku(t, 1), t), minimalProduct(sku(t, 2), t + "/missing"))))
                .isInstanceOfSatisfying(
                        CatalogImportException.class,
                        e -> assertThat(e.problems())
                                .singleElement()
                                .satisfies(p ->
                                        assertThat(p).contains(t + "/missing").contains(sku(t, 2))));

        assertThat(view.categoryId(t)).isNull();
        assertThat(view.productId(sku(t, 1))).isNull();
    }

    @Test
    void missingParentKeyFailsBeforeAnyWrite() {
        assertThatThrownBy(() -> importBatch(
                        List.of(category(t + "-other", t), category(t + "/child", t)),
                        List.of(minimalProduct(sku(t, 1), t + "-other"))))
                .isInstanceOf(CatalogImportException.class)
                .hasMessageContaining("needs its parent '" + t + "'");

        assertThat(view.categoryId(t + "-other")).isNull();
        assertThat(view.productId(sku(t, 1))).isNull();
    }

    @Test
    void parentMustBeInTheBatchEvenIfStored() {
        importBatch(List.of(category(t, t)), List.of());

        assertThatThrownBy(() -> catalogImport.upsertCategories(List.of(category(t + "/child", t))))
                .isInstanceOf(CatalogImportException.class);
    }

    @Test
    void aCurrencyOtherThanTheCatalogCurrencyIsRejected() {
        ProductImport usd = TestProducts.withPrice(minimalProduct(sku(t, 1), t), Money.of("10.00", "USD"));

        assertThatThrownBy(() -> importBatch(List.of(category(t, t)), List.of(usd)))
                .isInstanceOf(CatalogImportException.class)
                .hasMessageContaining("USD")
                .hasMessageContaining("TRY");
        assertThat(view.categoryId(t)).isNull();
    }

    @Test
    void movingACategoryToANewKeyEmitsOneEventPerProductWithTheNewCategory() {
        String oldLeaf = t + "-r1/x";
        List<ProductImport> before = List.of(fullProduct(sku(t, 1), oldLeaf), minimalProduct(sku(t, 2), oldLeaf));
        importBatch(List.of(category(t + "-r1", t), category(oldLeaf, t)), before);

        String newLeaf = t + "-r2/y";
        List<ProductImport> after =
                before.stream().map(p -> withCategory(p, newLeaf)).toList();
        ImportReport report = importBatch(
                List.of(
                        category(t + "-r1", t),
                        category(t + "-r2", t),
                        category(newLeaf, "Moved " + t, "Taşınan " + t)),
                after);

        assertThat(report).isEqualTo(new ImportReport(2, 0, 1, 0, 2, 0));
        UUID newRoot = view.categoryId(t + "-r2");
        UUID newCategory = view.categoryId(newLeaf);
        for (int n = 1; n <= 2; n++) {
            UUID id = productId(sku(t, n));
            List<EventRow> rows = view.forProduct(id);
            assertThat(rows).hasSize(2);
            JsonNode latest = rows.getLast().payload();
            assertThat(latest.get("version").asLong()).isEqualTo(1);
            assertThat(latest.get("categoryId").asString()).isEqualTo(String.valueOf(newCategory));
            assertThat(latest.get("categoryPath").values())
                    .extracting(JsonNode::asString)
                    .containsExactly(String.valueOf(newRoot), String.valueOf(newCategory));
            assertThat(PAYLOAD_SCHEMA.validate(latest)).isEmpty();
        }
        assertThat(view.categoryId(oldLeaf))
                .as("the old category is kept (no deletes)")
                .isNotNull();
    }

    @Test
    void renamingACategoryUpdatesItsSlugsAndEmitsNoProductEvents() {
        importBatch(List.of(category(t, t)), List.of(minimalProduct(sku(t, 1), t)));

        ImportReport report = importBatch(
                List.of(category(t, "Renamed " + t, "Yeniden Adlandırılmış " + t)),
                List.of(minimalProduct(sku(t, 1), t)));

        assertThat(report).isEqualTo(new ImportReport(0, 1, 0, 0, 0, 1));
        assertThat(jdbc.sql("SELECT slug_tr FROM commerce.category WHERE key = :key")
                        .param("key", t)
                        .query(String.class)
                        .single())
                .isEqualTo("yeniden-adlandirilmis-" + t);
        assertThat(view.backingRowCount(productId(sku(t, 1)))).isEqualTo(1);
    }

    @Test
    void productSlugsAreStoredForBothLocales() {
        importBatch(List.of(category(t, t)), List.of(fullProduct(sku(t, 1), t)));

        Product stored = products.findBySku(sku(t, 1)).orElseThrow();
        String suffix = "-" + sku(t, 1).toLowerCase(java.util.Locale.ROOT);
        assertThat(stored.slug())
                .isEqualTo(LocalizedText.of(
                        "kuzina-non-stick-frying-pan-28-cm" + suffix,
                        "kuzina-yapismaz-kizartma-tavasi-28-cm" + suffix));
    }

    /** Throws from a {@link ProductUpserted} listener that runs after the outbox projector, once armed. */
    static class FailAfterOutboxAppend {

        private final JdbcClient jdbc;
        private final AtomicBoolean armed = new AtomicBoolean();
        final AtomicReference<UUID> productId = new AtomicReference<>();
        final AtomicReference<Long> rowsSeenInTransaction = new AtomicReference<>();

        FailAfterOutboxAppend(JdbcClient jdbc) {
            this.jdbc = jdbc;
        }

        void arm() {
            armed.set(true);
        }

        @EventListener
        @Order(Ordered.LOWEST_PRECEDENCE)
        public void on(ProductUpserted event) {
            if (!armed.getAndSet(false)) {
                return;
            }
            productId.set(event.productId());
            rowsSeenInTransaction.set(jdbc.sql("SELECT count(*) FROM commerce.outbox_event WHERE aggregate_id = :id")
                    .param("id", event.productId())
                    .query(Long.class)
                    .single());
            throw new IllegalStateException("Simulated failure after the outbox append");
        }
    }

    @TestConfiguration(proxyBeanMethods = false)
    static class FailureInjection {

        @Bean
        FailAfterOutboxAppend failAfterOutboxAppend(JdbcClient jdbc) {
            return new FailAfterOutboxAppend(jdbc);
        }
    }
}
