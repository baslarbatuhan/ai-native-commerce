package com.ainativecommerce.commerce.catalog;

import java.time.OffsetDateTime;
import java.util.List;
import java.util.UUID;
import org.jspecify.annotations.Nullable;
import org.springframework.jdbc.core.simple.JdbcClient;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/** Reads product events the way the 1.4 indexer will: through the {@code commerce.catalog_events_v1} view. */
public final class CatalogEventsView {

    private final JdbcClient jdbc;
    private final JsonMapper json;

    public CatalogEventsView(JdbcClient jdbc, JsonMapper json) {
        this.jdbc = jdbc;
        this.json = json;
    }

    public record EventRow(
            long id,
            String txId,
            UUID eventId,
            String eventType,
            int schemaVersion,
            UUID aggregateId,
            JsonNode payload,
            OffsetDateTime occurredAt,
            @Nullable String traceParent) {}

    /** The product's events in consumer order ({@code tx_id, id}). */
    public List<EventRow> forProduct(UUID productId) {
        return jdbc.sql("""
                        SELECT id, tx_id::text AS tx_id, event_id, event_type, schema_version, aggregate_id,
                               payload::text AS payload, occurred_at, trace_parent
                        FROM commerce.catalog_events_v1
                        WHERE aggregate_id = :productId
                        ORDER BY tx_id, id""")
                .param("productId", productId)
                .query((rs, n) -> new EventRow(
                        rs.getLong("id"),
                        rs.getString("tx_id"),
                        rs.getObject("event_id", UUID.class),
                        rs.getString("event_type"),
                        rs.getInt("schema_version"),
                        rs.getObject("aggregate_id", UUID.class),
                        json.readTree(rs.getString("payload")),
                        rs.getObject("occurred_at", OffsetDateTime.class),
                        rs.getString("trace_parent")))
                .list();
    }

    /** Rows of the backing table for the product with {@code aggregate_type = 'product'} (the view's filter). */
    public long backingRowCount(UUID productId) {
        return jdbc.sql("""
                        SELECT count(*) FROM commerce.outbox_event
                        WHERE aggregate_type = 'product' AND aggregate_id = :productId""").param("productId", productId).query(Long.class).single();
    }

    /** All outbox rows of any type for the product, to prove nothing else was written. */
    public long anyRowCount(UUID productId) {
        return jdbc.sql("SELECT count(*) FROM commerce.outbox_event WHERE aggregate_id = :productId")
                .param("productId", productId)
                .query(Long.class)
                .single();
    }

    public @Nullable UUID productId(String sku) {
        return jdbc.sql("SELECT id FROM commerce.product WHERE sku = :sku")
                .param("sku", sku)
                .query(UUID.class)
                .optional()
                .orElse(null);
    }

    public @Nullable UUID categoryId(String key) {
        return jdbc.sql("SELECT id FROM commerce.category WHERE key = :key")
                .param("key", key)
                .query(UUID.class)
                .optional()
                .orElse(null);
    }
}
