# AI-Native Commerce — Product & Engineering Spec

> Status: **Draft v1** · Owner: Batuhan Baslar (Product Owner / Engineering Manager) · Last updated: 2026-12-09
>
> This document is the single source of truth for scope and sequencing. Architectural decisions
> are recorded separately as ADRs in `docs/adr/`. Any change to scope goes through this file.

---

## 1. Purpose

A bilingual (Turkish + English), multi-category e-commerce site built end to end. It has two goals:

1. **Portfolio / CV:** show production-grade skills in backend (Spring Boot), AI engineering
   (retrieval, LangGraph agents, evals), frontend (Next.js), and platform/DevOps (Kubernetes,
   Terraform, AWS, Grafana observability).
2. **Learning:** run the project like a small company, with a backlog, ADRs, PR reviews and CI
   gates. The engineering team is a set of Claude Code agents that the owner orchestrates.

### Guiding constraints

| Constraint | Implication |
|---|---|
| **Low budget** | Free or near-free choices by default. No always-on paid infrastructure. Hard spend caps everywhere. |
| **Small, shippable increments** | 5–10 h/week. Every increment is demoable and ends with merged, tested code. |
| **Industry-standard tech** | Prefer what appears in job postings (Spring Boot, Keycloak, Kubernetes, Helm, Terraform, AWS, Grafana, LangGraph). |
| **Public repo** | No secrets in git, ever. The README and docs are part of the product. |

---

## 2. Users & Product

### Personas

- **Shopper (guest):** browses and searches in TR or EN, using natural-language queries.
- **Shopper (registered):** cart, checkout, order history. Later: assistant and personalized recommendations.
- **Admin / merchant:** manages the catalog. Later: AI-assisted content tools.

### Catalog

- **Multi-category general store** with about 2,000 products across about 8 categories, seeded from
  **Amazon Berkeley Objects (ABO), CC BY 4.0** (ADR-0003). The derived subset is committed with attribution.
  ABO has no prices or reviews: prices are synthetic and deterministic, and reviews come in a later phase
  (synthetic and labelled, or an optional Amazon Reviews 2023 add-on fetched by script). **DummyJSON** is used
  for test fixtures only.
- **Bilingual content:** the primary text is English. Turkish titles and descriptions are generated
  by a **local open-source MT model** (e.g. Helsinki-NLP `opus-mt-tc-big-en-tr`, $0). ABO's native
  `tr_TR` listings (about 2k) serve as a reference set to evaluate translation quality.
- Product images link to the ABO public bucket in the MVP and are re-hosted on S3 + CloudFront in Phase 2.

### Payments

- A `PaymentProvider` port with adapters:
  - `MockPaymentProvider` for local dev and tests.
  - `StripePaymentProvider` (**test mode**, hosted Checkout + webhooks). This is the MVP adapter.
  - `IyzicoPaymentProvider` (sandbox) in a later phase, to prove the abstraction.
- Webhooks are idempotent: event IDs are persisted and orders follow an explicit state machine.

---

## 3. Architecture

```
                ┌───────────────────────────── Ingress (Traefik / NGINX) ─────────────────────────────┐
                │                                                                                      │
   Browser ──▶  Next.js storefront (SSR, i18n TR/EN, OIDC login  )                                     │
                │        │ REST (OpenAPI)                         │ REST / SSE                           │
                │        ▼                                        ▼                                      │
                │  commerce-service (Spring Boot, Modulith)   ai-service (FastAPI, Python)              │
                │   catalog · cart · order · payment · user    search · embeddings · (later) agents     │
                │        │                │  outbox events ──────▶ indexer                               │
                │        ▼                ▼                        ▼                                     │
                │   PostgreSQL (schemas: commerce, search[pgvector])  ·  Redis (later: cache/sessions)  │
                │                                                                                      │
                │   Keycloak (OIDC)          OpenTelemetry ──▶ Grafana LGTM (Loki/Grafana/Tempo/Mimir)  │
                └──────────────────────────────────────────────────────────────────────────────────────┘
```

### Components

| Component | Tech | Responsibility |
|---|---|---|
| `apps/storefront` | Next.js (App Router), TypeScript, Tailwind CSS, shadcn/ui, next-intl, OIDC client (Auth.js v5 or Better Auth, decided in 1.6) | SSR storefront, TR/EN routing, search UI, cart/checkout, (later) assistant chat UI |
| `services/commerce` | Java 25 LTS, Spring Boot 4.x, **Spring Modulith**, Spring Security (OAuth2 Resource Server), Spring Data JPA, Flyway, Testcontainers | Transactional core as a modular monolith. Modules: `catalog`, `cart`, `order`, `payment`, `customer`. Publishes domain events through a transactional outbox. |
| `services/ai` | Python 3.13, FastAPI, Pydantic, SQLAlchemy/psycopg, sentence-transformers (ONNX), **LangGraph** (Phase 3+), Anthropic SDK | Embedding, hybrid retrieval, search eval; later agents, recommendations and content generation |
| PostgreSQL | PostgreSQL + `pgvector` | One instance (cheap). `commerce` schema owned by commerce-service, `search` schema owned by ai-service. No cross-schema writes. |
| Keycloak | Keycloak (OIDC) | Identity: realms, `customer`/`admin` roles, social login later |
| Observability | OpenTelemetry SDKs/agents, `grafana/otel-lgtm` (dev), Grafana LGTM via Helm (k8s) | Traces, metrics and logs, with one Grafana dashboard per service and one for search quality |
| Contracts | OpenAPI 3.1 in `contracts/` | **Written before implementation**, so that parallel agents build against the same contract. TS client generated for the storefront. |

### Key technical decisions (to be captured as ADRs)

1. **Modular monolith + one AI service, not microservices.** Spring Modulith enforces module boundaries
   and the event-driven seams make a later split possible. This is cheaper on RAM and faster to build.
2. **Postgres + pgvector for search, no OpenSearch/Qdrant.** One database, so there is nothing extra to run.
   Hybrid search = Postgres full-text (`turkish` / `english` configs) + vector kNN, fused with
   **Reciprocal Rank Fusion**. This is revisited only if eval numbers demand it.
3. **Self-hosted multilingual embeddings** (candidates: `multilingual-e5-small` as default, `bge-m3`
   for quality). These are cross-lingual, so a TR query can match EN text. The choice is made by **measured eval**.
4. **Outbox + polling instead of Kafka** for catalog→index sync. Kafka/Redpanda is optional later.
5. **Keycloak for auth.** It is common in Java/Spring job postings, free, and identical locally and on k8s.
6. **LLM provider abstraction.** Claude is the default (Sonnet for the assistant, Haiku for bulk/cheap tasks,
   Batch API + prompt caching where possible). Model IDs come from config (current: `claude-sonnet-5-5`,
   `claude-haiku-5-5`). Ollama is a zero-cost fallback for local dev.

---

## 4. AI Features (full roadmap)

| Feature | Phase | Notes |
|---|---|---|
| **Hybrid search (TR/EN)** | **MVP** | BM25-style FTS + vector + RRF. Category/price filters. Golden-set eval (nDCG@10, Recall@20). **No LLM calls, $0.** |
| Query understanding | 3 | Haiku extracts structured filters from natural language ("under 2000 TL", "for winter camping"). Cached. |
| **Shopping assistant** | 3 | LangGraph agent with tools: `search_products`, `get_product`, `compare`, `add_to_cart` (human-in-the-loop confirm), `order_status`. Streaming over SSE, Postgres checkpointer, guardrails, budget guard. |
| **Recommendations** | 4 | "Similar products" (embedding kNN) → "For you" (user-event profile) → "Frequently bought together". Offline metrics + click-through dashboard. |
| **Admin / merchant AI** | 5 | Bilingual description generation, review summarization (Batch API), auto-categorization/tagging, content moderation. |

### LLM cost control (mandatory from Phase 3)

> ⚠️ The Claude **Max subscription does not include API usage**. The product's backend needs its own
> API key from the Claude Console, billed separately. Subscription credentials must not be used to power the app.

- A **hard monthly spend limit** is set in the Claude Console (start at **$5/month**, raise deliberately).
- An app-level **budget guard** tracks tokens and cost per feature in Postgres, blocks LLM calls once
  the monthly cap is reached, and falls back gracefully (assistant disabled, plain search still works).
- Haiku is the default model, and Sonnet is used only for the assistant's reasoning steps. Prompt caching
  for system prompts and tool definitions, and the Batch API for all offline jobs.
- Evals run **on manual trigger only** (`workflow_dispatch`), never on every push.
- LLM traces use the OpenTelemetry GenAI semantic conventions and go to Tempo (free, already running).
  Langfuse Cloud free tier is optional.

---

## 5. Infrastructure & Deployment

### Environments

| Env | Where | Cost | Purpose |
|---|---|---|---|
| `dev` | Docker Compose (Postgres, Keycloak, otel-lgtm), services run natively | $0 | Fast inner loop |
| `local-k8s` | `kind` cluster, Helm charts | $0 | Prod-like integration, Helm/ingress/observability practice |
| `demo` (AWS) | Terraform: a single ARM EC2 (`t4g.large`, spot where possible) running **k3s**, ECR, S3 + CloudFront, Secrets Manager, Route 53 (optional), **AWS Budgets alarms** | ≈ $0.07/h on demand; **created/destroyed on demand** (`task demo-up` / `task demo-down`) | Public demo, CV screenshots |
| `eks-proof` | The same Terraform with an EKS profile | A few $ per session | Run for a few hours to prove EKS works, record evidence, destroy |

**Cost rules:** no NAT Gateway, no ALB (k3s Traefik + Elastic IP), no always-on RDS (Postgres in-cluster
with nightly `pg_dump` to S3), ECR lifecycle policy, a budget alarm at $10/month, and every resource tagged `project=ai-native-commerce`.
On the AWS demo box, observability can be shipped to the **Grafana Cloud free tier** via Grafana Alloy to save RAM.

### CI/CD

- **GitHub Actions** (free for public repos): lint, unit tests, Testcontainers integration tests, OpenAPI
  contract checks, Docker builds (multi-arch for ARM), Trivy image scan.
- Phase 2: build → push to ECR → **Argo CD** (GitOps) syncs Helm releases on the demo cluster.
- Conventional Commits, protected `main`, PR required, squash merge.

---

## 6. Engineering Organization (Claude Code orchestration)

The project is run like a small company. The owner acts as **Product Owner + Engineering Manager**:
approves plans, reviews PRs, merges. Claude Code agents form the engineering team. The orchestration
follows Anthropic's current Claude Code guidance: a short and accurate `CLAUDE.md`; **explore → plan →
implement → verify** for every task; giving agents a way to **verify their own work** (tests, type
checks, screenshots); subagents for context isolation; skills for reusable procedures; and hooks for rules
that must hold deterministically.

### Team (`.claude/agents/`)

| Agent | Scope | Tools |
|---|---|---|
| `architect` | Breaks increments into tasks, writes plans/ADRs/OpenAPI contracts, owns cross-cutting decisions | Read-only + docs |
| `backend-engineer` | `services/commerce/**` | Full, Java toolchain |
| `ai-engineer` | `services/ai/**`, `data/**`, evals | Full, Python toolchain |
| `frontend-engineer` | `apps/storefront/**` | Full, Node toolchain, Playwright MCP, shadcn MCP |
| `devops-engineer` | `deploy/**`, `infra/**`, `.github/**` | Full, kubectl/helm/terraform (**no `apply` against AWS without approval**) |
| `qa-reviewer` | Reviews PRs against the spec, contracts and DoD; writes missing tests | Read + test runners |

### Workflow per increment

1. **Issue:** each increment in §8 becomes a GitHub Issue on a Projects board (Backlog → Ready → In Progress → Review → Done).
2. **Plan:** `architect` runs in plan mode and produces a task breakdown, file ownership, and any contract/ADR changes. **Contracts merge first.**
3. **Parallel build:** independent tasks run in **separate git worktrees** (one branch per task), **max 2–3 agents at once** (Max 5x plan budget). Tasks are split along ownership boundaries (backend / ai / frontend / devops) so that worktrees rarely conflict.
4. **Verify:** each agent must run its tests and checks and show the evidence (test output, screenshot via Playwright) before opening a PR.
5. **Review:** CI + `qa-reviewer` review + owner review → squash merge.
6. **Close-out:** update the docs (journal entry, ADRs and the ADR index in `docs/README.md`), refresh the graphify graph at phase boundaries.

### Hooks (`.claude/settings.json`)

Hooks are Python scripts in `.claude/hooks/`, so they behave the same on Windows and Linux.

- `PreToolUse` (`guard.py`): deny edits to `.env*` (except `.env.example`), `**/secrets/**`, Terraform state and keys. Deny force-pushes to `main`. Ask the owner before `terraform apply/destroy`, mutating `aws` CLI calls, and `kubectl`/`helm` against any non-`kind-*` context.
- `PostToolUse` (`format.py`): format the edited file (ruff for Python, prettier for the storefront). Java is formatted by Spotless in `mvnw verify` and pre-commit.
- Test discipline is enforced by the agent definitions, Superpowers' verification skill, and CI, not by a `Stop` hook (a blocking Stop hook risks loops and adds little).

### Project skills (`.claude/skills/`)

Superpowers provides the generic process (brainstorm → plan → TDD → worktrees → verification). Project skills
cover only project-specific procedures, and each one is created in the increment that first needs it:

- `adr` (Phase 0): writes an ADR from the template.
- `spring-module` (1.1): conventions for a new Spring Modulith module (package layout, events, tests).
- `api-contract` (1.1): edit OpenAPI → regenerate clients → contract tests.
- `search-eval` (1.5): run the golden-set eval and post the metrics diff to the PR.

### Working model

- **All code is written by Claude Code agents.** The owner does not hand-write code. The owner's job is to
  approve plans, review PRs and make product calls. Learning happens through PR descriptions (what changed
  and why), ADRs and journal entries, not through learning-mode output styles.
- Technical and tooling decisions are delegated to the agents (`architect` proposes, an ADR records them).
  The owner decides scope, priorities and anything that adds recurring cost.

### Tooling scope rule

**Everything in this section is project-scoped.** None of it changes the owner's global Claude Code setup.

| What | Where (committed unless noted) |
|---|---|
| Plugins | Installed with `--scope project` → `enabledPlugins` / `extraKnownMarketplaces` in `.claude/settings.json` |
| MCP servers | `.mcp.json` at repo root. Secrets only through `${ENV_VAR}` expansion, never literal. |
| Agents, skills, hooks | `.claude/agents/`, `.claude/skills/`, `.claude/settings.json` |
| Personal overrides | `.claude/settings.local.json` (gitignored) |
| Tool versions (Java, Node, Python, Terraform, kubectl, helm) | `mise.toml` |

If an installer writes to user scope (`~/.claude`), its settings are moved to project scope manually and the
user-scope entry is removed. Each tool's install step is verified during Phase 0.

### Knowledge layers (clear responsibilities, no overlap)

| Tool | Role |
|---|---|
| `CLAUDE.md` (root + per service) | Rules and commands only: how to build/test/run, conventions, "never do X". Kept short. |
| **Plain Markdown docs = `docs/`** | Company memory, versioned in git: `docs/adr/`, `docs/plans/`, `docs/runbooks/`, `docs/journal/` (weekly notes, phase retros). Indexes are plain Markdown tables (the ADR index in `docs/README.md` is maintained by the `adr` skill), so the docs read the same on GitHub and in any editor. Obsidian is optional and not required: no plugin-dependent content (no Dataview queries). Changes go through the normal PR flow. |
| **graphify** | Knowledge graph of code + docs, so agents query structure (`graphify callers/def/query`) instead of grepping. Installed project-scoped (`.claude/skills/graphify`, advisory hooks). The graph is built locally with `graphify update .` (AST-only, free) and is **not committed**. Optional: `graphify export obsidian --dir docs/graph` writes a local, gitignored view for anyone who browses `docs/` in Obsidian. |
| **Claude Code auto memory** | Cross-session memory of preferences and decisions (built in, zero setup). |
| ~~claude-mem~~ | **Deferred.** It installs only at user scope (a background worker, data in `~/.claude-mem`, a launcher on the user PATH), has sign-in, trial and telemetry on by default, and duplicates the built-in memory plus the `docs/` knowledge base. Revisit if the built-in memory proves insufficient. |

### Claude tooling by phase

Principle: **prefer a CLI over an MCP server** when one exists, because MCP tool definitions consume agent
context. MCP servers with write access to databases, clusters or cloud accounts are not allowed.

| Phase | Tool | Type | Purpose |
|---|---|---|---|
| 0 | **Superpowers** (`obra/superpowers`) | Plugin | Proven skills for brainstorming → plan → TDD → worktree/subagent execution. Replaces a hand-written `new-increment` skill. |
| 1.1 / 1.2 / 1.3 | **LSP plugins**: `jdtls-lsp` (Java, 1.1), `pyright-lsp` (Python, 1.2), `typescript-lsp` (1.3) | Plugins | Go-to-definition, references, diagnostics for agents. Each is installed with the first code in its language, together with its language-server binary pinned in `mise.toml`. |
| 0 | **Context7** | MCP | Up-to-date library docs. Agents must use it before touching unfamiliar or recently changed APIs. |
| 0 | `frontend-design` skill + **shadcn** MCP | Skill + MCP | UI quality and component registry |
| 0 | **Playwright** MCP | MCP | Visual verification and E2E evidence for UI PRs |
| 0 | `gh` CLI | CLI | Issues, PRs, Projects board (instead of the GitHub MCP) |
| 0 | **`claude-code-action`** | GitHub Action | Claude PR review in CI using the Max subscription token (`claude setup-token`, stored as a repo secret). Triggered only by a `claude-review` label to save quota. |
| 1 | **Stripe CLI** (+ Stripe MCP, test mode only) | CLI + MCP | `stripe listen` for webhook forwarding; inspecting test data |
| 1 | **Grafana** MCP (`grafana/mcp-grafana`) | MCP, read-only | Agents query logs, traces and metrics while debugging |
| 1 | **Postgres** MCP (read-only, dev DB only) | MCP | Query plans, index advice |
| 1 | `ranx` | Python lib | nDCG/Recall for the search eval |
| 2 | **HashiCorp Terraform** MCP | MCP | Provider/module docs |
| 2 | **AWS Labs** MCPs: Pricing, Documentation | MCP | Agents must estimate the cost of any new AWS resource before proposing it |
| 3 | **LangChain docs** MCP + **LangGraph Studio** | MCP + local app | LangGraph API docs; local agent-graph visualization and debugging |
| 3 | DeepEval or Ragas (decided by ADR) | Python lib | Assistant eval suite |

**Not used (on purpose):** the GitHub and Kubernetes MCP servers (CLIs cover them), write-enabled DB/cluster/cloud
MCPs, learning-mode output styles, paid SaaS (Sentry, Datadog, paid LangSmith).

### Developer tooling (non-Claude, all free)

- **Native Windows development:** the repo lives on Windows and Claude Code runs there. Docker Desktop (WSL2 backend) runs containers and `kind`. Every script must be cross-platform: no bash-only scripts; task automation goes through **Taskfile** (`go-task`, runs natively on Windows/Linux/macOS), and helper scripts are written in Python. CI runs on Linux, so the same tasks must pass on both.
- **`.gitattributes`** with `* text=auto eol=lf` (and `*.ps1 eol=crlf`) so that shell scripts, Dockerfiles and YAML stay LF on Windows.
- **mise** for pinned tool versions. **pre-commit** with gitleaks, hadolint, actionlint and the language formatters.
- **Renovate** for dependency update PRs.
- **k9s** for the owner to inspect clusters (agents use `kubectl`, guarded by hooks).

### Reference repos (read, don't install)

- `open-telemetry/opentelemetry-demo`: a fully instrumented e-commerce demo. Template for increment 1.9.
- `anthropics/claude-cookbooks`: *Contextual Retrieval* (BM25 + embeddings + reranking) and eval patterns, for 1.4/1.5.
- `spring-projects/spring-modulith` examples: module boundaries and events.
- MTEB leaderboard: multilingual/Turkish scores when shortlisting embedding models.

---

## 7. Repository Layout

```
ai-native-commerce/
├── apps/storefront/            # Next.js
├── services/commerce/          # Spring Boot (Modulith)
├── services/ai/                # FastAPI + LangGraph
├── contracts/                  # OpenAPI specs (source of truth for APIs)
├── data/                       # seed pipeline, translation, eval golden sets
├── deploy/helm/                # Helm charts (+ umbrella chart)
├── deploy/compose/             # docker-compose for dev deps
├── infra/terraform/            # AWS (demo + eks-proof profiles)
├── docs/                       # plain Markdown docs: adr/, plans/, runbooks/, journal/ (Obsidian optional)
├── .claude/                    # agents/, skills/, settings.json (hooks)
├── .github/workflows/
├── CLAUDE.md
├── SPEC.md
└── Taskfile.yml                # one entrypoint: task dev, task test, task k8s-up, task demo-up
```

---

## 8. Delivery Plan

Velocity assumption: **5–10 h/week**. Each increment is about 1 week of owner time and must be **demoable**.

### Definition of Done (every increment)

- Code merged to `main` through a PR with green CI.
- Unit tests plus at least one integration test (Testcontainers / API) for new behaviour.
- OpenAPI contract updated first, if an API changed.
- Telemetry: new endpoints are traced and visible in Grafana.
- Docs: README/runbook updated, ADR written for any non-trivial decision, journal entry added.

### Phase 0: Foundation & orchestration (≈1 week)

- **0.1** Monorepo skeleton, `Taskfile.yml`, `mise.toml`, `.editorconfig`, `.gitattributes`, `.gitignore`, pre-commit, license, README.
- **0.2** `CLAUDE.md`, agents, hooks, project skills. Project-scoped install of the Phase 0 tooling in §6 (Superpowers, Context7, graphify, frontend-design, shadcn MCP, Playwright MCP), docs knowledge base in `docs/` (plain Markdown). Verify that nothing landed in user scope.
- **0.3** ADR-0001 (stack and pinned versions, verified via Context7), ADR-0002 (modular monolith + AI service), ADR-0003 (dataset choice).
- **0.4** GitHub: protected `main`, Projects board, issue templates, CI skeleton (lint + build for each app), Renovate, label-triggered `claude-code-action` review.
- **0.5** `deploy/compose`: Postgres+pgvector, Keycloak, `grafana/otel-lgtm`. `task dev` brings them up.

### Phase 1: MVP, "Browse, search, buy" (≈6–8 weeks)

MVP scope: a guest can browse and search the catalog in TR or EN. A registered user can add items to
the cart and pay with Stripe test mode. The whole system runs on a local kind cluster with Grafana dashboards.
**No LLM calls in the MVP.**

- **1.1 Catalog core:** `catalog` module (products, categories, bilingual fields, price, stock), Flyway schema, read APIs (list/filter/paginate/detail), OpenAPI contract.
- **1.2 Seed pipeline:** download ABO listings → pick 8 balanced categories (~250 each) → clean → synthetic prices → local MT to Turkish (evaluated against native `tr_TR` listings) → commit the subset to `data/seed/` → import into catalog. Reproducible via `task data:seed`.
- **1.3 Storefront browse:** Next.js app with `/tr` and `/en` routes, home, category listing, product detail, shadcn/ui design system, SSR + SEO metadata.
- **1.4 Hybrid search:** ai-service embeds products (outbox-driven indexer), `/search` endpoint (FTS + pgvector + RRF, filters), search page in the storefront with facets.
- **1.5 Search eval:** golden set of about 60 TR/EN queries with relevance labels, nDCG@10 and Recall@20 script, comparison of embedding models, results in an ADR and a Grafana panel. *(Key AI-engineering artifact.)*
- **1.6 Auth:** Keycloak realm as code (exported JSON), OIDC login in the storefront (ADR: Auth.js v5, still beta, vs Better Auth, its successor), resource-server validation in commerce, `customer`/`admin` roles.
- **1.7 Cart & orders:** server-side cart for authenticated users, order creation, order state machine, order history page.
- **1.8 Payments:** `PaymentProvider` port, mock adapter, Stripe Checkout adapter, idempotent webhook handling, order → `PAID`.
- **1.9 Local k8s & observability:** Helm charts for all services, kind cluster via `task k8s-up`, ingress, Grafana LGTM, dashboards (RED metrics per service, search latency, checkout funnel).

**MVP exit criteria:** end-to-end demo on kind (search in Turkish → product → cart → Stripe test payment
→ order paid), traces visible across storefront → commerce → ai-service, search eval report published,
README with an architecture diagram and a short demo GIF.

### Phase 2: Cloud & platform (≈3–4 weeks)

- **2.1** Terraform: VPC (public subnets only), EC2 t4g + k3s bootstrap, ECR, S3 + CloudFront for images, Secrets Manager + External Secrets Operator, AWS Budgets alarms.
- **2.2** CD: GitHub Actions → ECR (multi-arch) → Argo CD GitOps.
- **2.3** TLS (cert-manager + Let's Encrypt), domain, `task demo-up` / `task demo-down`.
- **2.4** Observability on AWS (Grafana Cloud free tier via Alloy), SLOs + alerting.
- **2.5** `eks-proof` Terraform profile: deploy, capture evidence, destroy. Write the runbook.

### Phase 3: Shopping assistant (≈4–5 weeks)

- **3.1** LLM gateway in ai-service: provider abstraction, budget guard, OTel GenAI tracing, prompt caching.
- **3.2** Query understanding (NL → filters) feeding hybrid search.
- **3.3** LangGraph assistant v1, read-only: search, product details, compare. Streaming SSE chat UI.
- **3.4** Assistant v2: `add_to_cart` / `order_status` tools with human-in-the-loop confirmation, Postgres checkpointer for conversation memory.
- **3.5** Guardrails (prompt injection from product text, off-topic, PII) + assistant eval suite (task success, tool-call accuracy, LLM-as-judge on Haiku, manual trigger).

### Phase 4: Recommendations (≈3 weeks)

- **4.1** Event tracking (views, add-to-cart, purchases) via outbox → ai-service.
- **4.2** "Similar products" (vector kNN) on the PDP.
- **4.3** "For you" (user profile embedding from recent events) + "Frequently bought together" (co-occurrence).
- **4.4** Offline metrics + CTR dashboard in Grafana.

### Phase 5: Admin & merchant AI (≈3–4 weeks)

- **5.1** Admin panel (product CRUD, orders) behind the `admin` role.
- **5.2** Bilingual description generation with a review/approve flow.
- **5.3** Review summarization + auto-tagging/categorization (Batch API).
- **5.4** Content moderation for reviews.

### Phase 6: Hardening (ongoing)

- iyzico sandbox adapter. k6 load tests. OWASP ZAP + Trivy in CI. Rate limiting.
  Redis caching where measured. Cost dashboard (AWS + LLM spend). Optional: Kafka/Redpanda, splitting a Modulith module into its own service.

**Rough timeline:** Phase 0–1 ≈ 2 months, all phases ≈ 5–6 months at 5–10 h/week.

---

## 9. Non-Functional Requirements

| Area | Target |
|---|---|
| Search latency | p95 < 300 ms (local k8s, 2k products, excluding cold start) |
| Page performance | Lighthouse ≥ 90 performance/SEO on product pages |
| Availability (demo) | Best effort. SLOs are defined and measured, not guaranteed. |
| Security | OIDC everywhere, least-privilege IAM, no secrets in git (gitleaks in CI), dependency + image scanning |
| Accessibility | WCAG 2.1 AA for core flows (shadcn/Radix primitives) |
| i18n | All UI strings externalized. Prices in TRY/USD (display-only conversion, fixed rate in config). |
| Cost | AWS ≤ $10/month on average (budget alarm). Claude API hard cap starts at $5/month. |

---

## 10. Out of Scope (for now)

Real payments or shipping integrations, multi-vendor marketplace, mobile apps, inventory reservation at
scale, tax/invoicing (e-Fatura), email marketing, a multi-node HA production setup.

## 11. Risks & Open Questions

| Risk / question | Mitigation |
|---|---|
| Dataset licensing | Resolved by ADR-0003: ABO is CC BY 4.0 (attribution in README, NOTICE and site footer). Amazon Reviews 2023 has no stated licence, so it is script-only and never committed. |
| ABO text is sparse (few long descriptions) | Index name + bullet points + attributes. The search eval tells us if this is enough. |
| Turkish search quality (morphology) | Postgres `turkish` stemmer + multilingual embeddings, measured by the golden-set eval rather than guessed. |
| RAM on a single `t4g.large` (Keycloak + JVM + embeddings + LGTM) | Small embedding model, JVM tuning, Grafana Cloud for observability on AWS, spot instance. |
| Token budget for parallel agents (Max 5x) | Max 2–3 concurrent worktrees. Subagents for exploration to keep main contexts small. |
| Overlapping memory tools | Resolved: built-in auto memory + plain Markdown docs; claude-mem deferred (§6). |
| Too many MCP servers bloating agent context | CLI-first rule. MCPs are added only in the phase that needs them (§6). |
| `claude-code-action` consuming Max quota | Label-triggered only, never on every push |
| Scope creep | Anything not in §8 goes into the Backlog column, not into the current increment. |
