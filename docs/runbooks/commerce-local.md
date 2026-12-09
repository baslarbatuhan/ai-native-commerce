---
service: commerce
increment: "1.1"
updated: 2026-12-09
---

# Runbook: commerce service (local)

How to run, reset, inspect and debug `services/commerce` on a developer machine. The service's code conventions
are in `services/commerce/CLAUDE.md`; this page covers operations.

## Prerequisites

- Docker running, and the pinned toolchain installed (`task setup`).
- Dev dependencies started with `task dev`: Postgres 18 + pgvector on `:5432`, Keycloak on `:8180`, Grafana LGTM on
  `:3001` (OTLP on `:4317`/`:4318`). Together they use about 1.4 GB of RAM. Stop them with `task dev:down`.

## Run

```bash
task commerce:run          # Spring Boot with profile `dev` on http://localhost:8080
```

The `dev` profile imports `catalog/sample-catalog.json` at startup (6 categories, 24 products, 1 of them inactive).
The import is idempotent. The first start logs `Catalog import finished: categories 6/0/0, products 24/0/0
(created/updated/unchanged)`, and a restart logs `0/0/6, 0/0/24` and writes no outbox events.

**Port 8080 already in use?** Spring Boot reads `SERVER_PORT`:

```bash
SERVER_PORT=8082 task commerce:run             # Git Bash / Linux / macOS
$env:SERVER_PORT=8082; task commerce:run       # PowerShell
```

## Try the API

```bash
B=http://localhost:8080/api/v1
curl -s $B/categories                                            # tree with productCount
curl -s "$B/products?categoryId=<id>&minPrice=500&sort=price_asc&size=5"
curl -s $B/products/by-slug/kesme-tahtasi-kitbrdcho053           # either locale's slug works
curl -s $B/products/by-slug/chopping-board-kitbrdcho053
curl -s -i "$B/products?size=500"                                # 400 application/problem+json
```

The contract is `contracts/commerce.yaml`. Every error is an RFC 9457 problem whose `traceId` you can paste
into Grafana.

## Reset the data

| Goal | Command |
|---|---|
| Wipe **everything** (Postgres, Keycloak, Grafana volumes) | `task dev:reset`, then `task dev` |
| Wipe only the commerce schema | `docker compose -f deploy/compose/compose.yaml exec -T postgres psql -U anc -d anc -c "DROP SCHEMA commerce CASCADE; CREATE SCHEMA commerce;"` |

After either one, `task commerce:run` re-runs the Flyway migrations and re-imports the sample catalog.

> A re-seed creates **new product ids** (UUIDv7). From increment 1.4 on, a commerce-only reset must be followed by
> a search-index rebuild, or the index keeps entries for ids that no longer exist. `task dev:reset` avoids this,
> because it wipes the `search` schema as well.

## Read the outbox

Consumers read only through the versioned view (ADR-0004, `contracts/events/catalog_events_v1.md`):

```bash
docker compose -f deploy/compose/compose.yaml exec -T postgres psql -U anc -d anc -c \
  "SELECT event_type, payload->>'sku' AS sku, trace_parent FROM commerce.catalog_events_v1 ORDER BY tx_id, id LIMIT 5"
```

There is one `catalog.product.upserted` event for each created or changed product, and none for an unchanged
re-import.

## Find a trace, its logs and metrics (Grafana, http://localhost:3001)

- **Tempo**: Explore → Tempo → TraceQL `{resource.service.name="commerce"}`, or paste a problem's `traceId`. A
  `GET /api/v1/products` trace shows the HTTP server span, the Modulith span `Catalog > ProductController…`, and a
  JDBC `connection` span with `query`/`result-set` children.
- **Loki**: `{service_name="commerce"} | trace_id="<trace id>"`. Request log lines link back to Tempo.
- **Prometheus/Mimir**: `http_server_request_duration_seconds_count{service_name="commerce"}` by `http_route`,
  `http_request_method` and `http_response_status_code`. Metrics are pushed over OTLP once a minute, so use
  `rate(...[5m])` rather than `[1m]` for the first minutes.

The reference screenshots are in `docs/assets/1.1/`.

## Tests

```bash
task commerce:test                                   # unit + Testcontainers ITs + Spotless check (needs Docker)
task commerce:test -- -Dit.test=CatalogApiIT -Dtest=none -Dsurefire.failIfNoSpecifiedTests=false
task commerce:format                                 # spotless:apply
task test                                            # repo hook tests + commerce
```

## Troubleshooting

| Symptom | Cause / fix |
|---|---|
| `'mvnw.cmd' is not recognized` | cmd.exe ignores the current directory when `NoDefaultCurrentDirectoryInExePath` is set. Use the Task wrappers, which call `.\mvnw.cmd`. |
| Compiles with Java 21 / `release 25 not supported` | The global JDK shadows mise. Always run Maven through `mise exec` (the Task wrappers do). |
| `Port 8080 was already in use` | Another local service owns it. Use `SERVER_PORT` (see Run). |
| Validation messages in Turkish | Should not happen: messages are fixed to English. If one appears, a new constraint is missing its explicit message (see the `spring-module` skill). |
| CI `commerce` job: `wget: Failed to fetch …apache-maven-…-bin.zip` | A transient Maven Central download failure in the wrapper. Re-run the failed job. |
| Startup fails with `CatalogImportException` | The import file broke a rule. The message lists every problem with its SKU/key and JSON pointer. |
