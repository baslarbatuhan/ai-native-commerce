# Consumer contract: `commerce.catalog_events_v1`

Status: v1, introduced in increment 1.1 (ADR-0004). Consumer: the ai-service search indexer (1.4).
This view, together with the payload schema
[`catalog.product.upserted.v1.schema.json`](catalog.product.upserted.v1.schema.json), is the **only** part of
the `commerce` schema other services may read. Breaking changes create `catalog_events_v2`; `v1` is never
edited in place. Commerce's Flyway migration (`V2__outbox_schema.sql`) must produce exactly this view.

## View definition

```sql
CREATE VIEW commerce.catalog_events_v1 AS
SELECT id, tx_id, event_id, event_type, schema_version, aggregate_id, payload, occurred_at, trace_parent
FROM commerce.outbox_event
WHERE aggregate_type = 'product';
```

| Column | Postgres type | Null | Meaning |
|---|---|---|---|
| `id` | `bigint` | NOT NULL | Outbox row id (identity). Second component of the cursor. Not gap-free and not commit-ordered. |
| `tx_id` | `xid8` | NOT NULL | Id of the writing transaction (`pg_current_xact_id()`). First component of the cursor. |
| `event_id` | `uuid` | NOT NULL | Unique event id (UUIDv7); idempotency key. |
| `event_type` | `text` | NOT NULL | `catalog.product.upserted` (the only type in v1; consumers skip unknown types). |
| `schema_version` | `integer` | NOT NULL | Payload schema version; `1` here. |
| `aggregate_id` | `uuid` | NOT NULL | Product id; equals `payload.productId`. |
| `payload` | `jsonb` | NOT NULL | The event payload, valid against `catalog.product.upserted.v1.schema.json`. |
| `occurred_at` | `timestamptz` | NOT NULL | Time the event was written (transaction time). |
| `trace_parent` | `text` | NULL | W3C `traceparent` of the writing span (`00-<trace>-<span>-<flags>`); NULL when no span was active. Use it as a span **link**, not as a parent. |

## Backing table (commerce-internal, informative)

Consumers must not read it. It is listed so the T3 migration and this contract stay aligned.

```sql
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
```

## Polling query (gap-safe)

Identity values can commit out of order, so `id > :cursor` alone can skip rows. Only rows from transactions older
than the oldest still-running transaction are read, ordered by `(tx_id, id)`:

```sql
SELECT id, tx_id::text AS tx_id, event_id, event_type, schema_version,
       aggregate_id, payload, occurred_at, trace_parent
FROM commerce.catalog_events_v1
WHERE (tx_id, id) > (%(last_tx_id)s::xid8, %(last_id)s)
  AND tx_id < pg_snapshot_xmin(pg_current_snapshot())
ORDER BY tx_id, id
LIMIT %(batch)s;
```

- **xid8 in Python:** psycopg has no adapter for `xid8`, so select it as `tx_id::text` and pass the cursor back as
  text cast with `::xid8` (as above). Store the cursor in the consumer's own schema (`search.indexer_checkpoint`) as
  `text` or `numeric(20)`; `xid8` is an unsigned 64-bit value and does not fit `bigint` in general.
- **Start / replay:** the initial cursor is `('0', 0)`. Replaying from the start rebuilds an index, because each
  payload is a full snapshot.
- **Semantics:** at-least-once. Apply a payload only if `payload.version` is greater than the version already
  indexed for `aggregate_id`; deduplicate by `event_id` if needed. Advance the cursor only after the batch is applied.
- **Latency:** a long-running transaction anywhere on the instance holds back `xmin`; it delays delivery but never
  loses rows.
- **Access (from 1.4):** role `ai_service` with `USAGE` on schema `commerce` and `SELECT` on this view only.
