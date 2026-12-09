package com.ainativecommerce.commerce.catalog;

import static com.ainativecommerce.commerce.catalog.internal.TestProducts.category;
import static com.ainativecommerce.commerce.catalog.internal.TestProducts.fullProduct;
import static com.ainativecommerce.commerce.catalog.internal.TestProducts.minimalProduct;
import static com.ainativecommerce.commerce.catalog.internal.TestProducts.sku;
import static com.ainativecommerce.commerce.catalog.internal.TestProducts.token;
import static org.assertj.core.api.Assertions.assertThat;

import com.ainativecommerce.commerce.TestcontainersConfiguration;
import java.util.List;
import java.util.UUID;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.context.annotation.Import;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.modulith.test.ApplicationModuleTest;
import org.springframework.modulith.test.AssertablePublishedEvents;
import org.springframework.modulith.test.Scenario;
import org.springframework.test.context.ActiveProfiles;
import tools.jackson.databind.json.JsonMapper;

/**
 * The catalog module bootstrapped alone (plus the shared {@code outbox} and {@code shared} modules): an import
 * creates rows and publishes {@link ProductUpserted}, one per created product.
 */
@ApplicationModuleTest
@Import(TestcontainersConfiguration.class)
@ActiveProfiles("test")
class CatalogImportModuleIT {

    @Autowired
    CatalogImport catalogImport;

    @Autowired
    JdbcClient jdbc;

    @Autowired
    JsonMapper json;

    @Test
    void importCreatesRowsAndPublishesProductUpserted(AssertablePublishedEvents events) {
        String t = token();
        String leaf = t + "/cookware";
        CatalogImportBatch batch = new CatalogImportBatch(
                List.of(category(leaf, t), category(t, t)),
                List.of(fullProduct(sku(t, 1), leaf), minimalProduct(sku(t, 2), t)));

        ImportReport report = catalogImport.importCatalog(batch);

        assertThat(report).isEqualTo(new ImportReport(2, 0, 0, 2, 0, 0));
        CatalogEventsView view = new CatalogEventsView(jdbc, json);
        UUID first = view.productId(sku(t, 1));
        UUID second = view.productId(sku(t, 2));
        assertThat(first).isNotNull();
        assertThat(second).isNotNull();
        assertThat(view.categoryId(t)).isNotNull();
        assertThat(view.categoryId(leaf)).isNotNull();

        assertThat(events.ofType(ProductUpserted.class)).hasSize(2);
        assertThat(events)
                .contains(ProductUpserted.class)
                .matchingValue(ProductUpserted::productId, first)
                .matchingValue(ProductUpserted::version, 0L);
        assertThat(events).contains(ProductUpserted.class).matchingValue(ProductUpserted::productId, second);
    }

    @Test
    void reimportPublishesNothing(AssertablePublishedEvents events) {
        String t = token();
        CatalogImportBatch batch = new CatalogImportBatch(List.of(category(t, t)), List.of(fullProduct(sku(t, 1), t)));
        catalogImport.importCatalog(batch);
        assertThat(events.ofType(ProductUpserted.class)).hasSize(1);

        ImportReport again = catalogImport.importCatalog(batch);

        assertThat(again).isEqualTo(new ImportReport(0, 0, 1, 0, 0, 1));
        assertThat(events.ofType(ProductUpserted.class)).hasSize(1);
    }

    @Test
    void scenarioDeliversTheEventAndItsOutboxRow(Scenario scenario) {
        String t = token();
        CatalogImportBatch batch =
                new CatalogImportBatch(List.of(category(t, t)), List.of(minimalProduct(sku(t, 1), t)));
        CatalogEventsView view = new CatalogEventsView(jdbc, json);

        scenario.stimulate(() -> catalogImport.importCatalog(batch))
                .andWaitForEventOfType(ProductUpserted.class)
                .matching(event -> event.productId().equals(view.productId(sku(t, 1))))
                .toArriveAndVerify(event -> assertThat(view.forProduct(event.productId()))
                        .singleElement()
                        .satisfies(row ->
                                assertThat(row.payload().get("sku").asString()).isEqualTo(sku(t, 1))));
    }
}
