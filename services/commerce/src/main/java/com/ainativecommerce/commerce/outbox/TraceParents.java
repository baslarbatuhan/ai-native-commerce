package com.ainativecommerce.commerce.outbox;

import io.micrometer.tracing.Span;
import io.micrometer.tracing.TraceContext;
import io.micrometer.tracing.Tracer;
import java.util.regex.Pattern;
import org.jspecify.annotations.Nullable;

/** Formats the current span as a W3C {@code traceparent} header value for {@link OutboxMessage#traceParent()}. */
public final class TraceParents {

    private static final Pattern TRACE_ID = Pattern.compile("[0-9a-f]{32}");
    private static final Pattern SPAN_ID = Pattern.compile("[0-9a-f]{16}");
    private static final String INVALID_TRACE_ID = "0".repeat(32);
    private static final String INVALID_SPAN_ID = "0".repeat(16);

    private TraceParents() {}

    /** The current span's {@code traceparent}, or {@code null} when no (valid) span is active. */
    public static @Nullable String current(@Nullable Tracer tracer) {
        if (tracer == null) {
            return null;
        }
        Span span = tracer.currentSpan();
        return span == null ? null : of(span.context());
    }

    /** Formats {@code 00-<trace-id>-<span-id>-<flags>}, or returns {@code null} for an invalid context. */
    public static @Nullable String of(TraceContext context) {
        String traceId = context.traceId();
        String spanId = context.spanId();
        if (!TRACE_ID.matcher(traceId).matches()
                || !SPAN_ID.matcher(spanId).matches()
                || INVALID_TRACE_ID.equals(traceId)
                || INVALID_SPAN_ID.equals(spanId)) {
            return null;
        }
        String flags = Boolean.TRUE.equals(context.sampled()) ? "01" : "00";
        return "00-" + traceId + "-" + spanId + "-" + flags;
    }
}
