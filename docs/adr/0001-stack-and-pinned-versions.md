---
number: 1
title: Technology stack and pinned versions
status: accepted
date: 2026-12-09
deciders: [architect, owner]
tags: [stack, tooling]
---

# ADR-0001: Technology stack and pinned versions

## Context

SPEC §3 fixes the stack families (Spring Boot, FastAPI + LangGraph, Next.js, Postgres + pgvector, Keycloak,
Grafana LGTM, Kubernetes, Terraform). Agents write all code, so versions must be **explicit and reproducible**:
an agent working from memory would otherwise mix Spring Boot 3 and 4 APIs, or Next.js 14 and 16 conventions.
Development happens on native Windows and CI on Linux, so the toolchain must install identically on both.
All versions below were checked against their official release sources on 2026-12-09.

## Options considered

### Option A: Each developer/agent installs tools globally
- Cons: drift between machines and CI; the machine already has Java 21 and Node 24 globally, which conflict with the targets.

### Option B: Dev containers for everything
- Cons: heavy on Windows; the agents and IDE tooling would run outside the container anyway.

### Option C: `mise.toml` for CLI tools/runtimes + pinned image tags + build-tool wrappers
- Pros: one file, works on Windows and Linux (`jdx/mise-action` in CI), per-project versions that don't touch
  global installs; Maven wrapper and lockfiles pin libraries.

## Decision

**Option C.** Runtimes and CLIs are pinned in `mise.toml`; tasks run them through `mise exec`.

| Area | Choice | Version |
|---|---|---|
| Java | Eclipse Temurin (LTS) | 25.0.5.1 |
| Backend framework | Spring Boot / Spring Modulith | 4.2.0 / 2.2.0 |
| Java build | Maven via wrapper (`mvnw`) | wrapper-pinned. Maven over Gradle: more common in enterprise job postings, simpler for agents. |
| Node.js | LTS "Lithium" | 26.15.0 |
| Package manager (JS) | pnpm | 12.28.0 |
| Frontend | Next.js / next-intl | 16.5.x / 4.17.x |
| Python | CPython | 3.14.11. 3.15 is out, but graphify and sentence-transformers top out at 3.14. |
| Python packaging | uv | 0.13.13 |
| AI service | FastAPI / LangGraph (Phase 3) | 0.166.x / 1.3.x |
| Database | PostgreSQL + pgvector | **18** (18.7) + 0.8.7 (`pgvector/pgvector:0.8.7-pg18`). 19.0 is three weeks old; N-1 keeps the managed-Postgres (RDS) option open. |
| Identity | Keycloak | 26.8.2 |
| Observability (dev) | `grafana/otel-lgtm` | 0.42.0 |
| Tasks | go-task (`Taskfile.yml`, schema v3) | 3.55.0 |
| Kubernetes tooling | kind / kubectl / Helm | 0.33.0 / 1.37.3 / 4.3.3 |
| IaC | Terraform | 1.17.3 |
| Quality | ruff / pre-commit (+ gitleaks, actionlint) | 0.17.6 / 4.7.0 |
| Knowledge graph | graphify | 0.9.128 |

Library versions (Spring, npm, PyPI) are pinned in each service's lockfile when the service is created.
The table records the intended baseline.

**Deferred decisions:** storefront OIDC client (Auth.js v5 is still beta and now part of Better Auth) is decided in increment 1.6.

## Consequences

- Positive: `task setup` reproduces the toolchain on any machine; CI uses the same file; global Java 21 / Node 24
  stay untouched for other projects.
- Negative: commands must go through `mise exec`/Task when a global version would shadow the pinned one
  (Java, Node, Python are on the machine PATH ahead of mise shims on Windows).
- Follow-ups: Renovate keeps `mise.toml`, image tags and lockfiles current through PRs.

## Revisit when

A pinned version leaves support, or a library we need requires a newer runtime.

## Sources

Adoptium API (LTS), spring.io blog (Boot 4.2.0, 2026-11-19), Spring Modulith 2.2.0 pom, nodejs.org releases,
npm registry (next, next-intl, next-auth), PyPI (fastapi, langgraph, torch, sentence-transformers, graphifyy),
postgresql.org versioning, Docker Hub (pgvector, otel-lgtm), quay.io (Keycloak), GitHub releases (task, kind, helm, terraform).
