package com.ainativecommerce.commerce.catalog.internal;

import static org.assertj.core.api.Assertions.assertThat;

import com.ainativecommerce.commerce.CommerceIntegrationTest;
import com.ainativecommerce.commerce.catalog.CatalogEventsView;
import com.ainativecommerce.commerce.catalog.CatalogEventsView.EventRow;
import com.ainativecommerce.commerce.catalog.ImportReport;
import java.util.List;
import java.util.UUID;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.jdbc.core.simple.JdbcClient;
import tools.jackson.databind.json.JsonMapper;

/**
 * The startup loader imports {@code anc.catalog.import.location} inside a {@code catalog.import} observation, so the
 * seeded outbox rows carry a {@code trace_parent}; running it again writes nothing.
 */
@CommerceIntegrationTest(properties = "anc.catalog.import.location=classpath:catalog/test-catalog.json")
class ImportFileLoaderIT {

    private static final List<String> SKUS = List.of("FIXTURE0001", "FIXTURE0002", "FIXTURE0003");

    @Autowired
    ImportFileLoader loader;

    @Autowired
    JdbcClient jdbc;

    @Autowired
    JsonMapper json;

    @Test
    void startupImportWroteRowsAndTracedEvents() {
        CatalogEventsView view = new CatalogEventsView(jdbc, json);

        assertThat(view.categoryId("fixture-home")).isNotNull();
        assertThat(view.categoryId("fixture-home/cookware")).isNotNull();
        assertThat(view.categoryId("fixture-shoes")).isNotNull();
        for (String sku : SKUS) {
            UUID id = view.productId(sku);
            assertThat(id).as(sku).isNotNull();
            List<EventRow> rows = view.forProduct(id);
            assertThat(rows).hasSize(1);
            assertThat(rows.getFirst().traceParent())
                    .as("seeded rows carry the loader observation's trace")
                    .matches("00-[0-9a-f]{32}-[0-9a-f]{16}-01");
        }
        String inactive = jdbc.sql("SELECT status FROM commerce.product WHERE sku = 'FIXTURE0003'")
                .query(String.class)
                .single();
        assertThat(inactive).isEqualTo("INACTIVE");
    }

    @Test
    void runningTheLoaderAgainWritesNothing() {
        CatalogEventsView view = new CatalogEventsView(jdbc, json);

        ImportReport report = loader.load();

        assertThat(report).isEqualTo(new ImportReport(0, 0, 3, 0, 0, 3));
        for (String sku : SKUS) {
            assertThat(view.backingRowCount(view.productId(sku))).isEqualTo(1);
        }
    }
}
