package com.ainativecommerce.commerce.catalog.web;

import static org.assertj.core.api.Assertions.assertThat;

import com.ainativecommerce.commerce.CommerceIntegrationTest;
import io.opentelemetry.api.common.AttributeKey;
import io.opentelemetry.api.trace.SpanId;
import io.opentelemetry.api.trace.SpanKind;
import io.opentelemetry.sdk.testing.exporter.InMemorySpanExporter;
import io.opentelemetry.sdk.trace.SpanProcessor;
import io.opentelemetry.sdk.trace.data.SpanData;
import io.opentelemetry.sdk.trace.export.SimpleSpanProcessor;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.TestConfiguration;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Import;
import org.springframework.test.web.servlet.assertj.MockMvcTester;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/**
 * ADR-0007: a catalog request is traced with an HTTP server span (OTel semantic conventions) and JDBC child spans,
 * and problem responses carry the request's trace id. Spans are captured by an in-memory exporter behind a
 * synchronous span processor; OTLP export stays off ({@code test} profile).
 */
@CommerceIntegrationTest
@AutoConfigureMockMvc
@Import(TracingIT.InMemorySpans.class)
class TracingIT {

    private static final String INVALID_SPAN_ID = SpanId.getInvalid();

    @Autowired
    MockMvcTester mvc;

    @Autowired
    JsonMapper json;

    @Autowired
    InMemorySpanExporter spans;

    @BeforeEach
    void reset() {
        spans.reset();
    }

    @Test
    void listProductsHasAServerSpanWithJdbcChildSpans() {
        assertThat(mvc.get().uri("/api/v1/products?size=5&sort=price_asc")).hasStatusOk();

        SpanData server = serverSpan("GET /api/v1/products");
        assertThat(server.getParentSpanId())
                .as("the server span is the trace root")
                .isEqualTo(INVALID_SPAN_ID);
        assertThat(server.getAttributes().asMap().keySet())
                .extracting(AttributeKey::getKey)
                .contains("http.route", "http.request.method", "http.response.status_code");
        List<SpanData> trace = spans.getFinishedSpanItems().stream()
                .filter(s -> s.getTraceId().equals(server.getTraceId()))
                .toList();
        List<SpanData> jdbc = trace.stream()
                .filter(s -> s.getKind() == SpanKind.CLIENT)
                .filter(s -> s.getName().equals("query") || s.getName().equals("connection"))
                .toList();

        assertThat(jdbc.stream().map(SpanData::getName))
                .as("JDBC spans in trace %s: %s", server.getTraceId(), names(trace))
                .contains("connection", "query");
        assertThat(jdbc).allSatisfy(span -> {
            assertThat(span.getStartEpochNanos()).isGreaterThanOrEqualTo(server.getStartEpochNanos());
            assertThat(span.getEndEpochNanos()).isLessThanOrEqualTo(server.getEndEpochNanos());
            assertThat(parentChainReaches(span, server, trace))
                    .as("%s descends from the server span", span.getName())
                    .isTrue();
        });
    }

    @Test
    void aProblemCarriesTheTraceIdOfItsServerSpan() {
        var result = mvc.get()
                .uri("/api/v1/products/0193f0a1-4c2e-7b5d-9a10-3e5f7c9d1b2a")
                .exchange();
        assertThat(result).hasStatus(404);

        JsonNode problem = json.readTree(result.getResponse().getContentAsByteArray());
        SpanData server = serverSpan("GET /api/v1/products/{productId}");
        assertThat(problem.get("traceId").asString()).isEqualTo(server.getTraceId());
    }

    private SpanData serverSpan(String name) {
        List<SpanData> servers = spans.getFinishedSpanItems().stream()
                .filter(s -> s.getKind() == SpanKind.SERVER)
                .toList();
        return servers.stream()
                .filter(s -> s.getName().equals(name))
                .findFirst()
                .orElseThrow(() -> new AssertionError("No server span " + name + " in " + names(servers)));
    }

    /**
     * Whether the parent chain of {@code span} leads to {@code ancestor}. Between them sits Spring Modulith's module
     * span ({@code Catalog > ProductController.listProducts(..)}). Modulith's {@code ModuleEntryInterceptor} caches its
     * {@code ObservationRegistry} in a static map per module, so when other test contexts started earlier in this JVM,
     * the module span is reported to their tracer and never reaches this exporter. A parent that was not exported here
     * is therefore accepted as that module span; the caller checks that the span is in the trace and time window.
     */
    private static boolean parentChainReaches(SpanData span, SpanData ancestor, List<SpanData> trace) {
        Map<String, SpanData> byId = new HashMap<>();
        trace.forEach(s -> byId.put(s.getSpanId(), s));
        SpanData current = span;
        while (true) {
            String parentId = current.getParentSpanId();
            if (parentId.equals(ancestor.getSpanId())) {
                return true;
            }
            SpanData parent = byId.get(parentId);
            if (parent == null) {
                return !parentId.equals(INVALID_SPAN_ID); // the module span, exported to another context's tracer
            }
            current = parent;
        }
    }

    private static List<String> names(List<SpanData> spans) {
        return spans.stream().map(s -> s.getKind() + " " + s.getName()).toList();
    }

    @TestConfiguration(proxyBeanMethods = false)
    static class InMemorySpans {

        @Bean
        InMemorySpanExporter inMemorySpanExporter() {
            return InMemorySpanExporter.create();
        }

        /** Boot adds every {@code SpanProcessor} bean to the tracer provider; this one exports synchronously. */
        @Bean
        SpanProcessor inMemorySpanProcessor(InMemorySpanExporter exporter) {
            return SimpleSpanProcessor.create(exporter);
        }
    }
}
