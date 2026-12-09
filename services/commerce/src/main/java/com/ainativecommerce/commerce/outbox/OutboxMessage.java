package com.ainativecommerce.commerce.outbox;

import java.util.Objects;
import java.util.UUID;
import org.jspecify.annotations.Nullable;

/**
 * One event to append to {@code commerce.outbox_event} (ADR-0004).
 *
 * @param aggregateType the aggregate kind, e.g. {@code product}; consumer views filter on it
 * @param aggregateId the aggregate's id
 * @param eventType the versioned event name, e.g. {@code catalog.product.upserted}
 * @param schemaVersion the payload schema version
 * @param payload the payload object, serialized to JSON with the application's Jackson mapper
 * @param traceParent the W3C {@code traceparent} of the writing span, or {@code null} when no span is active
 */
public record OutboxMessage(
        String aggregateType,
        UUID aggregateId,
        String eventType,
        int schemaVersion,
        Object payload,
        @Nullable String traceParent) {

    public OutboxMessage {
        Objects.requireNonNull(aggregateType, "aggregateType");
        Objects.requireNonNull(aggregateId, "aggregateId");
        Objects.requireNonNull(eventType, "eventType");
        Objects.requireNonNull(payload, "payload");
        if (schemaVersion < 1) {
            throw new IllegalArgumentException("schemaVersion must be >= 1");
        }
    }
}
