---
number: 2
title: Modular monolith for commerce plus one Python AI service
status: accepted
date: 2026-12-09
deciders: [architect, owner]
tags: [architecture]
---

# ADR-0002: Modular monolith for commerce plus one Python AI service

> Refined by [ADR-0004](0004-catalog-search-sync-outbox.md) (outbox moved to 1.1). Cross-reference only; this decision is unchanged.

## Context

The system needs a transactional commerce core (catalog, cart, orders, payments, customers) and AI capabilities
(embeddings, hybrid search, later LangGraph agents and recommendations). Constraints from SPEC §1:
one developer at 5–10 h/week orchestrating Claude Code agents, a tight budget (the AWS demo runs on a single
`t4g.large` with about 8 GB RAM), and a portfolio goal of showing both Spring Boot and Python AI-engineering skills.

## Options considered

### Option A: Microservices from day one (one service per domain + Kafka + API gateway)
- Pros: looks "enterprise"; independent deployability.
- Cons: about 6–8 JVMs + Kafka would not fit the RAM budget; distributed transactions (cart → order → payment)
  add sagas before there is any business value; much slower MVP.
- Cost: needs a larger instance or managed Kafka, so more than $40/month extra.

### Option B: Single Java application including AI (Spring AI + LangGraph4j)
- Pros: one runtime, one language.
- Cons: the AI ecosystem (LangGraph, sentence-transformers, eval tooling) is Python-first; weaker AI-engineer story.

### Option C: Spring Boot modular monolith (Spring Modulith) + one FastAPI AI service
- Pros: module boundaries are verified by tests (`ApplicationModules.verify()`), with events between modules, so a
  module can be extracted later; transactions stay local; only 2 app runtimes; each language is used where its
  ecosystem is strongest.
- Cons: two stacks to maintain; needs a sync mechanism between the catalog and the search index.

## Decision

We choose **Option C**. `services/commerce` is a Spring Boot + Spring Modulith application with modules `catalog`,
`cart`, `order`, `payment` and `customer`. `services/ai` is a FastAPI service that owns search, embeddings and later
agents. They share one PostgreSQL instance with **separate schemas** (`commerce`, `search`) and never write to
each other's schema. Catalog changes reach the AI service through a **transactional outbox** that the AI service
polls (no message broker yet).

## Consequences

- Positive: an MVP that fits in RAM and time; clear seams for a later service split; a strong two-stack portfolio story.
- Negative: polling adds seconds of indexing latency (acceptable for a catalog); two CI pipelines.
- Follow-ups: outbox table and polling contract defined in increment 1.4; Kafka/Redpanda stays an optional Phase 6 item.

## Revisit when

A module needs independent scaling or deployment cadence, or outbox polling lag exceeds 30 s at p95.
