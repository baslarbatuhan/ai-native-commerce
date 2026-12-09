package com.ainativecommerce.commerce.catalog.internal;

import static org.assertj.core.api.Assertions.assertThat;

import com.ainativecommerce.commerce.CommerceIntegrationTest;
import com.ainativecommerce.commerce.catalog.CatalogEventsView;
import com.ainativecommerce.commerce.catalog.CatalogEventsView.EventRow;
import com.ainativecommerce.commerce.catalog.ImportReport;
import io.micrometer.observation.Observation;
import io.micrometer.observation.ObservationHandler;
import io.micrometer.tracing.handler.TracingObservationHandler;
import java.util.List;
import java.util.UUID;
import java.util.concurrent.CopyOnWriteArrayList;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.TestConfiguration;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Import;
import org.springframework.jdbc.core.simple.JdbcClient;
import tools.jackson.databind.json.JsonMapper;

/**
 * The startup loader imports {@code anc.catalog.import.location} inside a {@code catalog.import} observation: every
 * seeded outbox row carries that observation's trace (not merely some JDBC span's), and running it again writes
 * nothing.
 */
@CommerceIntegrationTest(properties = "anc.catalog.import.location=classpath:catalog/test-catalog.json")
@Import(ImportFileLoaderIT.CaptureImportTraces.class)
class ImportFileLoaderIT {

    private static final List<String> SKUS = List.of("FIXTURE0001", "FIXTURE0002", "FIXTURE0003");

    @Autowired
    ImportFileLoader loader;

    @Autowired
    ImportTraceRecorder importTraces;

    @Autowired
    JdbcClient jdbc;

    @Autowired
    JsonMapper json;

    @Test
    void startupImportWroteRowsAndEventsInTheImportTrace() {
        CatalogEventsView view = new CatalogEventsView(jdbc, json);
        assertThat(importTraces.traceIds)
                .as("a catalog.import observation ran at startup")
                .isNotEmpty();
        String importTraceId = importTraces.traceIds.getFirst(); // the startup run is always the first

        assertThat(view.categoryId("fixture-home")).isNotNull();
        assertThat(view.categoryId("fixture-home/cookware")).isNotNull();
        assertThat(view.categoryId("fixture-shoes")).isNotNull();
        for (String sku : SKUS) {
            UUID id = view.productId(sku);
            assertThat(id).as(sku).isNotNull();
            List<EventRow> rows = view.forProduct(id);
            assertThat(rows).hasSize(1);
            assertThat(rows.getFirst().traceParent())
                    .as("seeded row of %s belongs to the catalog.import trace", sku)
                    .matches("00-" + importTraceId + "-[0-9a-f]{16}-01");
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

    /** Records the trace id of every {@code catalog.import} observation when it stops. */
    static class ImportTraceRecorder implements ObservationHandler<Observation.Context> {

        final List<String> traceIds = new CopyOnWriteArrayList<>();

        @Override
        public boolean supportsContext(Observation.Context context) {
            return ImportFileLoader.OBSERVATION_NAME.equals(context.getName());
        }

        @Override
        public void onStop(Observation.Context context) {
            TracingObservationHandler.TracingContext tracing =
                    context.get(TracingObservationHandler.TracingContext.class);
            if (tracing != null && tracing.getSpan() != null) {
                traceIds.add(tracing.getSpan().context().traceId());
            }
        }
    }

    @TestConfiguration(proxyBeanMethods = false)
    static class CaptureImportTraces {

        @Bean
        ImportTraceRecorder importTraceRecorder() {
            return new ImportTraceRecorder();
        }
    }
}
