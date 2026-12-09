---
number: 7
title: Commerce observability through Spring Boot's native OpenTelemetry support
status: accepted
date: 2026-12-09
deciders: [architect, owner]
tags: [observability, backend]
---

# ADR-0007: Commerce observability through Spring Boot's native OpenTelemetry support

## Context

Definition of Done (SPEC §8): new endpoints are traced and visible in Grafana. Dev runs commerce natively against
`grafana/otel-lgtm` (OTLP on `localhost:4317/4318`). The MVP exit criteria need traces across
storefront → commerce → ai-service, and 1.9 needs RED dashboards per service. The ai-service (Python) will use the
OTel SDK directly, so consistent semantic conventions help the dashboards. Spring Boot 4.2 ships
`spring-boot-starter-opentelemetry` (verified in the Boot 4.2 starter list and the observability reference).

## Options considered

### Option A: OpenTelemetry Java agent (`-javaagent`)
- Pros: zero code; broad auto-instrumentation (JDBC, HTTP clients, logs); OTel semantic conventions.
- Cons: it is a second instrumentation model next to Micrometer. Agent support for new Boot/Spring majors
  (Boot 4.2 / Framework 7.1) can lag. It must be wired into `task commerce:run`, tests, the Dockerfile and Helm.
  Slower startup.
- Cost: $0.

### Option B: OpenTelemetry Spring Boot starter (OTel community)
- Pros: configured in `application.yaml`; works without an agent.
- Cons: the OTel docs page does not state Boot 4 support (unverified), and it duplicates Boot's own OTel auto-config.
- Cost: $0.

### Option C: Spring Boot native support: `spring-boot-starter-opentelemetry` (Micrometer Observation → OTel)
- Pros: supported by the Spring team for Boot 4.2. Traces go through the Micrometer Tracing OTel bridge with
  OTLP export, and metrics through the Micrometer OTLP registry (both included in the starter). One shared endpoint
  property (`management.opentelemetry.otlp.endpoint`), `OTEL_*` env-var mapping, and
  `management.observations.conventions=open-telemetry` (new in 4.2) for OTel semantic conventions. Works the same
  in tests, `task commerce:run`, containers and native images.
- Cons: logs need the OTel Logback appender (`io.opentelemetry.instrumentation:opentelemetry-logback-appender-1.0`)
  plus a small initializer bean that calls `OpenTelemetryAppender.install(openTelemetry)`. JDBC spans need
  `net.ttddyy.observation:datasource-micrometer-spring-boot` 2.x (the line for Boot 4). Fewer libraries are
  auto-instrumented than with the agent.
- Cost: $0.

## Decision

We choose **Option C**, configured as follows:

- `spring-boot-starter-opentelemetry` and `spring-boot-starter-actuator` (health/info/metrics exposure only).
- Logs: OTel Logback appender in `logback-spring.xml` plus an `OpenTelemetryAppender` installer bean. Console stays
  human-readable in dev (structured JSON is the k8s profile's job in 1.9).
- JDBC: `datasource-micrometer-spring-boot` (query spans, with parameter values **off**).
- Module interactions: `spring-modulith-observability-core` (runtime) for per-module spans and event counters.
- Config: `spring.application.name=commerce` (service.name),
  `management.opentelemetry.otlp.endpoint=http://localhost:4318` (overridable with `OTEL_EXPORTER_OTLP_ENDPOINT`),
  `management.observations.conventions=open-telemetry`, `management.tracing.sampling.probability=1.0`
  (Phase 1 traffic is tiny; lower it on AWS through the environment).
- Tests: export disabled. One integration test asserts that a server span for `GET /api/v1/products` and a child JDBC
  span exist, using `spring-boot-starter-opentelemetry-test` or an in-memory span exporter.
- Outbox rows store the current W3C `traceparent` (ADR-0004) so the 1.4 indexer can link its span.

## Consequences

- Positive: one instrumentation model, configured in YAML; no agent to ship; OTel-conformant names line up with
  the Python service for the 1.9 dashboards.
- Negative / accepted trade-offs: three extra small dependencies and an initializer bean. Libraries without a
  Micrometer observation (none in 1.1) need manual observations.
- Follow-ups: 1.1 verifies in Grafana (Tempo trace screenshot in the PR). 1.9 adds dashboards, JSON logs and
  per-environment sampling.

## Revisit when

An instrumentation gap blocks a debugging task (a library with no Micrometer support), or cross-service trace
propagation fails in the 1.4/1.9 end-to-end trace.
