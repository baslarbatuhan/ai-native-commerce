# Project knowledge base

This folder holds plain Markdown docs, versioned with the code. `SPEC.md` at the repo root defines scope; these docs
record how and why we build it. Any Markdown viewer works (GitHub, an IDE); Obsidian is optional and not required.

| Folder | Contents |
|---|---|
| [adr/](adr/) | Architecture Decision Records: one decision per file, numbered, immutable once accepted (supersede, don't edit) |
| [plans/](plans/) | Increment plans written by the `architect` agent before implementation |
| [runbooks/](runbooks/) | How to operate things: local setup, deploys, incident steps |
| [journal/](journal/) | Weekly notes and phase retrospectives (ISO week: `2026-W50.md`) |

## Decision log

One row per ADR, in number order. The `adr` skill adds the row when it writes an ADR, and updates the status
when an ADR is accepted or superseded.

| ADR | Title | Status | Date |
|---|---|---|---|
| [0001](adr/0001-stack-and-pinned-versions.md) | Technology stack and pinned versions | accepted | 2026-12-09 |
| [0002](adr/0002-modular-monolith-and-ai-service.md) | Modular monolith for commerce plus one Python AI service | accepted | 2026-12-09 |
| [0003](adr/0003-seed-catalog-dataset.md) | Seed catalog from Amazon Berkeley Objects (CC BY 4.0) | accepted | 2026-12-09 |
| [0004](adr/0004-catalog-search-sync-outbox.md) | Catalog to search sync through a hand-rolled outbox read by the AI service | accepted | 2026-12-09 |
| [0005](adr/0005-bilingual-catalog-content.md) | Bilingual catalog content - storage, API exposure and slugs | accepted | 2026-12-09 |
| [0006](adr/0006-money-representation.md) | Money representation - NUMERIC with ISO currency, decimal strings in the API | accepted | 2026-12-09 |
| [0007](adr/0007-commerce-observability-otel.md) | Commerce observability through Spring Boot's native OpenTelemetry support | accepted | 2026-12-09 |
| [0008](adr/0008-contract-first-enforcement.md) | Contract-first enforcement - hand-written OpenAPI 3.1, linted, with response-validation tests | accepted | 2026-12-09 |
| [0009](adr/0009-local-mt-ctranslate2-opus-mt.md) | Local EN→TR machine translation with CTranslate2 (int8) from the official OPUS-MT release | accepted | 2026-12-09 |
| [0010](adr/0010-seed-pipeline-artifacts-and-import.md) | Seed pipeline - committed artifacts, local caches and a one-shot import through the commerce loader | accepted | 2026-12-09 |
| [0011](adr/0011-mt-evaluation-against-native-tr.md) | Machine-translation evaluation against ABO's native tr_TR listings (report-only, with a smoke floor) | accepted | 2026-12-09 |

## Optional: graph view

`graphify export obsidian --dir docs/graph` writes a local, gitignored graph export that Obsidian can browse.
It is optional; agents use the `graphify` CLI (`graphify query`, `graphify def`, ...) instead.
