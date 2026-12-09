package com.ainativecommerce.commerce.outbox;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

import io.micrometer.tracing.Span;
import io.micrometer.tracing.TraceContext;
import io.micrometer.tracing.Tracer;
import org.junit.jupiter.api.Test;

class TraceParentsTest {

    private static TraceContext context(String traceId, String spanId, Boolean sampled) {
        TraceContext context = mock(TraceContext.class);
        when(context.traceId()).thenReturn(traceId);
        when(context.spanId()).thenReturn(spanId);
        when(context.sampled()).thenReturn(sampled);
        return context;
    }

    @Test
    void formatsASampledContext() {
        assertThat(TraceParents.of(context("4bf92f3577b34da6a3ce929d0e0e4736", "00f067aa0ba902b7", true)))
                .isEqualTo("00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01");
    }

    @Test
    void marksAnUnsampledOrUndecidedContext() {
        assertThat(TraceParents.of(context("4bf92f3577b34da6a3ce929d0e0e4736", "00f067aa0ba902b7", false)))
                .endsWith("-00");
        assertThat(TraceParents.of(context("4bf92f3577b34da6a3ce929d0e0e4736", "00f067aa0ba902b7", null)))
                .endsWith("-00");
    }

    @Test
    void rejectsInvalidIds() {
        assertThat(TraceParents.of(context("0".repeat(32), "00f067aa0ba902b7", true)))
                .isNull();
        assertThat(TraceParents.of(context("4bf92f3577b34da6a3ce929d0e0e4736", "0".repeat(16), true)))
                .isNull();
        assertThat(TraceParents.of(context("not-hex", "00f067aa0ba902b7", true)))
                .isNull();
        assertThat(TraceParents.of(context("", "", true))).isNull();
    }

    @Test
    void usesTheTracersCurrentSpan() {
        Span span = mock(Span.class);
        TraceContext context = context("4bf92f3577b34da6a3ce929d0e0e4736", "00f067aa0ba902b7", true);
        when(span.context()).thenReturn(context);
        Tracer tracer = mock(Tracer.class);
        when(tracer.currentSpan()).thenReturn(span);

        assertThat(TraceParents.current(tracer)).isEqualTo("00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01");
    }

    @Test
    void isNullWithoutACurrentSpan() {
        assertThat(TraceParents.current(null)).isNull();
        assertThat(TraceParents.current(Tracer.NOOP)).isNull();
    }
}
