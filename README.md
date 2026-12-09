# AI-Native Commerce

A bilingual (Turkish/English) multi-category e-commerce platform built end to end as an **AI-engineering and
platform portfolio project**: Spring Boot modular monolith, a Python AI service (hybrid search → LangGraph
shopping assistant → recommendations), Next.js storefront, Keycloak, Grafana observability, Kubernetes and
Terraform on AWS. The project is run like a small engineering org, with the work done by a team of Claude Code
agents (architect, backend, AI, frontend, DevOps, QA) under a human product owner.

> **Status:** Phase 1 (MVP) in progress. Increment 1.1 (catalog core) is done: the commerce service serves a
> bilingual catalog API with a transactional outbox, contract tests and OpenTelemetry traces in Grafana.
> See [`SPEC.md`](SPEC.md) for scope and roadmap, and [`docs/adr/`](docs/adr/) for decisions.

## Architecture (target)

```
Next.js storefront ──REST──▶ commerce-service (Spring Boot 4, Modulith) ──outbox──▶ ai-service (FastAPI)
        │                     catalog · cart · order · payment · customer            hybrid search · agents
        └─────────────────────────────── PostgreSQL 18 + pgvector ◀──────────────────────┘
Keycloak (OIDC) · OpenTelemetry → Grafana LGTM · kind (local) / k3s on AWS (demo) · Terraform · Argo CD
```

## Roadmap

| Phase | Scope |
|---|---|
| 0 | Repo, toolchain, agent team, dev stack, CI |
| 1 (MVP) | Catalog ✅, TR/EN storefront, **hybrid search + eval**, Keycloak auth, cart, Stripe (test) checkout, local k8s + Grafana ← *current* |
| 2 | AWS via Terraform (on-demand k3s demo, EKS proof), GitOps CD |
| 3 | LangGraph shopping assistant with evals, guardrails and an LLM budget guard |
| 4 | Recommendations |
| 5 | Admin/merchant AI (descriptions, review summaries, tagging, moderation) |

## Getting started

Prerequisites: Git, Docker Desktop, [mise](https://mise.jdx.dev) (on PATH with its shims).
Works on native Windows, Linux and macOS.

```bash
task setup   # first time: installs the pinned toolchain from mise.toml + git hooks
             # (bootstrap without Task: `mise install && mise exec -- task setup`)
task dev     # Postgres+pgvector :5432 · Keycloak :8180 · Grafana :3001
task --list  # everything else
```

### Commerce service

```bash
task commerce:run    # http://localhost:8080, imports a 24-product sample catalog (needs `task dev`)
curl -s localhost:8080/api/v1/categories
curl -s "localhost:8080/api/v1/products?sort=price_asc&size=5"
task commerce:test   # unit + Testcontainers integration tests
```

The API contract is [`contracts/commerce.yaml`](contracts/commerce.yaml). Traces, logs and metrics are in Grafana at
`localhost:3001`. The runbook [`docs/runbooks/commerce-local.md`](docs/runbooks/commerce-local.md) covers resets,
the outbox, finding a trace and troubleshooting.

## Repository layout

| Path | Contents |
|---|---|
| `apps/storefront` | Next.js storefront *(Phase 1)* |
| `services/commerce` | Spring Boot 4 + Modulith service: catalog module, outbox, read API |
| `services/ai` | FastAPI AI service *(Phase 1)* |
| `contracts/` | OpenAPI and event/import JSON Schema contracts, written before implementation |
| `data/` | Seed pipeline and eval sets |
| `deploy/` | Docker Compose (dev), Helm charts |
| `infra/terraform` | AWS infrastructure *(Phase 2)* |
| `docs/` | Obsidian vault: ADRs, plans, runbooks, journal |
| `.claude/` | Agent team, hooks, skills (project-scoped Claude Code config) |

## Data attribution

Catalog data and images will come from **Amazon Berkeley Objects** © Amazon.com, licensed under
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), modified (subset, translated, synthetic prices).
Not affiliated with or endorsed by Amazon. See [ADR-0003](docs/adr/0003-seed-catalog-dataset.md).

## License

[MIT](LICENSE)
