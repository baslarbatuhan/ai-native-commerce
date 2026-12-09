-- One Postgres instance, one schema per owner (ADR-0002). Runs once, on first container start.
CREATE EXTENSION IF NOT EXISTS vector;

CREATE SCHEMA IF NOT EXISTS commerce;  -- owned by services/commerce (Flyway)
CREATE SCHEMA IF NOT EXISTS search;    -- owned by services/ai
CREATE SCHEMA IF NOT EXISTS keycloak;  -- owned by Keycloak
