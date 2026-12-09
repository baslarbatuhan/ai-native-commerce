---
number: 4
title: Catalog to search sync through a hand-rolled outbox read by the AI service
status: accepted
date: 2026-12-09
deciders: [architect, owner]
tags: [architecture, events, data]
---

# ADR-0004: Catalog to search sync through a hand-rolled outbox read by the AI service

## Context

SPEC §3 (decision 4) and ADR-0002 call for a transactional outbox that the Python ai-service polls (no broker,
$0), and ADR-0002 forbids cross-schema **writes**. Issue #1 (increment 1.1) needs an event on product
create/update, and increment 1.4 consumes it in Python. 1.1 has **no public write API**: products come from an
internal path (the 1.2 seed importer). Spring Modulith 2.2 offers an Event Publication Registry (EPR) and event
externalization, so we have to decide whether to use them or build a small outbox ourselves.

## Options considered

### Option A: Use Modulith's EPR table (`event_publication`) as the feed
- Pros: no code of our own.
- Cons: the EPR is a per-listener delivery log, not a feed. Rows exist only for registered Java
  `@TransactionalEventListener`s, `event_type` is a Java class name, and the payload is a serialized Java record.
  The row lifecycle (`completion-mode` update/delete/archive, staleness, resubmission) belongs to the framework, and
  its schema already changed in 2.0 (`use-legacy-structure`). Python would be coupled to framework internals.

### Option B: Modulith event externalization (`@Externalized`, `externalization.mode=outbox`)
- Pros: framework-supported and ready for a broker later.
- Cons: the supported targets are Kafka, AMQP, JMS and Spring Messaging, so we would need a broker or a custom
  transport. Outbox mode delegates to Namastack or JobRunr, a third-party dependency for a 2k-product catalog.
- Cost: a broker container (Kafka/RabbitMQ, roughly 0.5–1 GB RAM) on the single `t4g.large`.

### Option C: Hand-rolled `commerce.outbox_event`, exposed through a versioned view the ai-service polls read-only
- Pros: about 100 lines of code. The event format is ours and versioned in `contracts/`. Python only needs SQL.
  The row is written in the same transaction as the product, so the write is atomic.
- Cons: we own the ordering and gap handling (solved below). It is a cross-schema **read**.

### Option D: Same table, served by an internal HTTP feed (`GET /internal/v1/catalog/events?after=`)
- Pros: strict schema isolation, and no DB grants for the ai-service.
- Cons: commerce must be up for indexing. It adds an endpoint, internal auth, a contract and pagination, and the
  same gap-safe cursor logic is still needed behind it. The ai-service already connects to the same Postgres.

### Option E: CDC (Debezium)
- Cons: needs Kafka Connect, so it breaks the RAM and cost budget. Rejected.

## Decision

We choose **Option C**.

- **Table** `commerce.outbox_event`: `id bigint identity`, `tx_id xid8 default pg_current_xact_id()`,
  `event_id uuid` (idempotency key), `aggregate_type`, `aggregate_id`, `event_type`
  (`catalog.product.upserted`), `schema_version`, `payload jsonb`, `occurred_at`, `trace_parent` (W3C).
  Index `(tx_id, id)`.
- **Consumer contract:** view `commerce.catalog_events_v1` (product events only), specified column by column
  (types, nullability, polling query, xid8 handling in psycopg) in `contracts/events/catalog_events_v1.md`, plus
  the payload JSON Schema `contracts/events/catalog.product.upserted.v1.schema.json`. A breaking change adds
  `_v2`; it never edits `_v1`.
- **Writer:** inside its transaction, `catalog` publishes `ProductUpserted` (a Spring event). A synchronous
  `@EventListener` in `catalog` maps it to the v1 payload and calls the `outbox` module's `OutboxAppender`, so the
  product and outbox rows commit or roll back together. An upsert that changes nothing emits nothing. `outbox` is a
  generic shared Modulith module, reused by order events in 4.1.
- **Gap-safe polling** (sequence values can commit out of order, so `id > cursor` alone can skip rows; the
  canonical, driver-ready version is in `contracts/events/catalog_events_v1.md`):
  ```sql
  SELECT * FROM commerce.catalog_events_v1
  WHERE (tx_id, id) > (:last_tx_id, :last_id)
    AND tx_id < pg_snapshot_xmin(pg_current_snapshot())   -- only fully finished transactions
  ORDER BY tx_id, id LIMIT :batch;
  ```
  Delivery is at-least-once. The consumer stores its cursor in its own schema (`search.indexer_checkpoint`) and
  applies a payload only if `payload.version` is newer than the indexed one.
- **Cross-schema reads are acceptable** under four rules: read-only; only through `commerce.*_v<N>` views that are
  part of `contracts/`; a dedicated role (`ai_service`) with `USAGE` on `commerce` and `SELECT` on those views
  only (role created in 1.4 for dev, 1.9 for k8s); and never base tables. Writes still never cross schemas.
- **Internal write path:** `catalog` exposes a Java-only module API `CatalogImport` (idempotent upserts keyed by
  `sku` and category `key`). Its callers are integration tests and a startup loader
  (`anc.catalog.import.location`) that reads the `contracts/seed/catalog-import.v1.schema.json` format: sample data
  in 1.1, the ABO seed in 1.2. HTTP write APIs come only with the Phase 5 admin, behind the `admin` role.
- **Categories in the import:** a category's parent is derived from its key prefix (`home-kitchen/cookware` →
  `home-kitchen`), and every parent key must be in the file. Moving a category therefore means a new key: its
  products' `categoryKey` changes, so their content (`categoryId`, `categoryPath`) changes, their version is bumped
  and one event per product is emitted. Renaming or reordering a category emits no product events, because the
  payload carries category ids only (names come from the category tree API).
- **Retention:** no purge in Phase 1. A new index bootstraps by replaying from cursor `(0,0)`; each payload is a
  full snapshot, so the last event per product wins.
- **Modulith EPR** is not used in 1.1. It arrives with the first asynchronous cross-module listener (1.7), with its
  table created by Flyway in `commerce` (`spring.modulith.events.jdbc.schema=commerce`).

This refines ADR-0002 (it does not change its decision) and moves its "outbox defined in 1.4" follow-up to 1.1.

## Consequences

- Positive: $0, no new runtime component. Python consumes plain SQL plus a JSON Schema. Atomic writes, replayable
  index, and the trace continues into the indexer through `trace_parent`.
- Negative / accepted trade-offs: the ai-service depends on the `commerce` DB being reachable (same instance
  anyway). Polling latency is seconds. The xid8 filter must be kept exactly as written. The snapshot `xmin` is
  instance-wide, so a long-running transaction anywhere on the instance (Keycloak, a stuck session) **delays**
  delivery but never loses rows. The dev and k8s Postgres set `idle_in_transaction_session_timeout` (1.4/1.9).
- Follow-ups: 1.1 builds the table, view, writer and a consumer-query integration test. 1.4 adds the `ai_service`
  role and grants, plus the Python poller. 1.9 adds role grants in Helm. `LISTEN/NOTIFY` wake-ups are optional if
  latency ever matters.

## Revisit when

Outbox lag exceeds 30 s at p95 (ADR-0002), `outbox_event` passes 1M rows or replay takes more than 60 s, or a
second consumer needs push delivery (then externalize to a broker, Option B).
