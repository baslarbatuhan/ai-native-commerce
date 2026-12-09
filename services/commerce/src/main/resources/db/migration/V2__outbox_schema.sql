-- Transactional outbox (ADR-0004) and its consumer view. Both must match contracts/events/catalog_events_v1.md
-- exactly (OutboxViewContractIT checks it). The view is versioned: a breaking change adds catalog_events_v2 in a new
-- migration; v1 is never edited in place.

CREATE TABLE commerce.outbox_event (
    id             bigint      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tx_id          xid8        NOT NULL DEFAULT pg_current_xact_id(),
    event_id       uuid        NOT NULL DEFAULT uuidv7() UNIQUE,
    aggregate_type text        NOT NULL,
    aggregate_id   uuid        NOT NULL,
    event_type     text        NOT NULL,
    schema_version integer     NOT NULL,
    payload        jsonb       NOT NULL,
    occurred_at    timestamptz NOT NULL DEFAULT now(),
    trace_parent   text
);
CREATE INDEX outbox_event_cursor_idx ON commerce.outbox_event (tx_id, id);

CREATE VIEW commerce.catalog_events_v1 AS
SELECT id, tx_id, event_id, event_type, schema_version, aggregate_id, payload, occurred_at, trace_parent
FROM commerce.outbox_event
WHERE aggregate_type = 'product';
