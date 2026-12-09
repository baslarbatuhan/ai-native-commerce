---
number: 8
title: Contract-first enforcement - hand-written OpenAPI 3.1, linted, with response-validation tests
status: accepted
date: 2026-12-09
deciders: [architect, owner]
tags: [api, testing, tooling]
---

# ADR-0008: Contract-first enforcement - hand-written OpenAPI 3.1, linted, with response-validation tests

## Context

SPEC §3/§6 and CLAUDE.md: contracts in `contracts/` are written and merged **before** implementation, so parallel
agents build against the same contract. Something must stop the implementation from drifting from the contract.
Constraints: OpenAPI 3.1, Spring Boot 4 / Jackson 3, Windows + Linux, $0, and agents must find the workflow obvious.

## Options considered

### Option A: Generate server interfaces and DTOs (`openapi-generator-maven-plugin`, `spring`, `interfaceOnly`)
- Pros: drift becomes a compile error.
- Cons: the generator's feature table lists only OAS2/OAS3 with no 3.1 entry, so 3.1 constructs
  (`type: [x, "null"]`, `examples`, `propertyNames`) are a risk. `useSpringBoot4`/`useJackson3` are recent options.
  The generated DTOs fight our value objects (`Money`, `LocalizedText`), and the generated code is noisy to review.
- Cost: $0.

### Option B: Code-first (springdoc generates the spec)
- Cons: inverts "contract first"; the spec is only available after the code. Rejected.

### Option C: Hand-written controllers, with tests validating real responses against the contract, plus contract lint
- Pros: OpenAPI 3.1 schemas *are* JSON Schema 2020-12, so a JSON Schema validator checks actual responses
  against `contracts/commerce.yaml` exactly (`com.networknt:json-schema-validator` 3.x: Jackson 3, Draft 2020-12,
  OpenAPI 3.1 dialect). Redocly CLI lints the contract itself (problem-details, examples valid against schemas).
  Idiomatic Spring code.
- Cons: drift is caught by tests, not the compiler, so every operation and documented status needs a test.
- Cost: $0 (Redocly CLI is MIT and runs through `npx` on the mise-pinned Node).

## Decision

We choose **Option C**.

- **Lint:** `task contracts:lint` runs `@redocly/cli@2.89.0 lint` with `contracts/redocly.yaml` (recommended ruleset
  plus `operation-4xx-problem-details-rfc7807`, `operation-4xx-response`, `no-invalid-media-type-examples` and
  `no-invalid-schema-examples` as errors). Justified exceptions go into `contracts/.redocly.lint-ignore.yaml`, one
  JSON pointer each, with a reason. It runs in CI on every PR.
- **Validation tests (commerce):** a test helper loads `contracts/commerce.yaml` (path from the repo root) and validates
  every integration-test response body against the operation's documented response schema for that status
  (`200` and each documented `4xx`). Each operation in the contract must have at least one validated test. A test
  enumerates the contract's operations and fails if one is missing.
- **Request-parameter drift:** a parameterized test derived from the contract sends, for **every** constrained
  query and path parameter (pattern, format, enum, minimum/maximum, type), at least one violating value and expects
  `400` with `type` `https://ai-native-commerce.example/problems/validation-error` and an `errors[]` entry naming
  that parameter. A parameter constraint added to the contract without matching server validation fails this test.
- **Problem types** are absolute, non-dereferenceable URIs under `https://ai-native-commerce.example/problems/`
  (`.example` is reserved, RFC 9457 allows non-resolvable type URIs); the table in `commerce.yaml` is the registry.
- **Event and import formats:** JSON Schema files in `contracts/events/` and `contracts/seed/`, validated with the
  same library in commerce tests and with `jsonschema` in Python (1.2, 1.4).
- **Versioning:** additive changes bump `info.version` minor. Breaking changes need a new path version
  (`/api/v2`) or a new view/schema version, and a superseding note in the contract PR.
- **Clients:** the storefront generates TypeScript types from the contract in 1.3 (the tool is decided there,
  `openapi-typescript` being the default candidate).
- The `api-contract` skill documents this loop (edit → lint → contract PR → tests → clients).

## Consequences

- Positive: 3.1 is used fully; no generated code in review; one validator for REST, events and seed files.
- Negative / accepted trade-offs: the safety net is test coverage (enforced by the operations-coverage test).
- Follow-ups: 1.1 builds the validator helper and wires `contracts:lint` into CI. A breaking-change diff (`oasdiff`)
  in CI is optional once there is a second contract consumer (1.3).

## Revisit when

A contract drift reaches `main` despite the tests, or openapi-generator lists full OAS 3.1 support for `spring`.

## Implementation notes

- 2026-12-09 (increment 1.1): the validation helper reads `contracts/commerce.yaml` from the classpath copy that the
  commerce build makes of `contracts/**`, not from a repo-root path. The decision itself is unchanged.
