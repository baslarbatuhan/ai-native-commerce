package com.ainativecommerce.commerce.outbox.internal;

import com.ainativecommerce.commerce.outbox.OutboxAppender;
import com.ainativecommerce.commerce.outbox.OutboxMessage;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.stereotype.Component;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;
import tools.jackson.databind.json.JsonMapper;

/**
 * Writes outbox rows with plain JDBC on the connection bound to the caller's transaction. {@code id},
 * {@code tx_id}, {@code event_id} and {@code occurred_at} come from the column defaults
 * ({@code pg_current_xact_id()}, {@code uuidv7()}, {@code now()}), so they are always assigned by Postgres.
 */
@Component
class JdbcOutboxAppender implements OutboxAppender {

    private static final String INSERT = """
            INSERT INTO commerce.outbox_event
                (aggregate_type, aggregate_id, event_type, schema_version, payload, trace_parent)
            VALUES (:aggregateType, :aggregateId, :eventType, :schemaVersion, CAST(:payload AS jsonb), :traceParent)
            """;

    private final JdbcClient jdbc;
    private final JsonMapper jsonMapper;

    JdbcOutboxAppender(JdbcClient jdbc, JsonMapper jsonMapper) {
        this.jdbc = jdbc;
        this.jsonMapper = jsonMapper;
    }

    @Override
    @Transactional(propagation = Propagation.MANDATORY)
    public void append(OutboxMessage message) {
        jdbc.sql(INSERT)
                .param("aggregateType", message.aggregateType())
                .param("aggregateId", message.aggregateId())
                .param("eventType", message.eventType())
                .param("schemaVersion", message.schemaVersion())
                .param("payload", jsonMapper.writeValueAsString(message.payload()))
                .param("traceParent", message.traceParent())
                .update();
    }
}
