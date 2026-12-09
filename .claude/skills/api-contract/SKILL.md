---
name: api-contract
description: Change an API or data contract in contracts/ (OpenAPI commerce.yaml, event JSON Schemas and views in contracts/events/, seed import schemas in contracts/seed/) and carry the change through lint, a contract-only PR, contract tests, clients and the implementation. Use before adding or changing any endpoint, parameter, response field, problem type, outbox event or import format.
---

# Changing a contract (contract first, ADR-0008)

The files in `contracts/` are the source of truth. Code follows them, never the other way round.
Read `docs/adr/0008-contract-first-enforcement.md` and the "Conventions" section of `info.description` in
`contracts/commerce.yaml` before editing.

## The loop

1. **Edit `contracts/*`** on a branch of its own (`feat/<issue>-<slug>-contract`):
   - OpenAPI 3.1 in `contracts/commerce.yaml`: every path under `/api/v1`; every 4xx is
     `application/problem+json` with a `type` from the problem-type table; optional members are omitted, never
     `null`; every schema, parameter and response has an `example` that validates.
   - Events: `contracts/events/<type>.v<N>.schema.json` (JSON Schema 2020-12, with `examples`) and the view contract
     `contracts/events/<view>_v<N>.md`. Import formats: `contracts/seed/<name>.v<N>.schema.json`.
2. **Lint:** `task contracts:lint`. It must report 0 errors **and** 0 warnings. A justified exception goes into
   `contracts/.redocly.lint-ignore.yaml` (one JSON pointer per entry, with a reason comment). Never relax a rule in
   `contracts/redocly.yaml` to make a change pass. For JSON Schemas, check that they compile and that their
   `examples` validate (Draft 2020-12): with Python `jsonschema`, `Draft202012Validator.check_schema(schema)` and then
   `Draft202012Validator(schema, format_checker=FormatChecker())` over each entry in `examples`
   (`uv run --no-project --with jsonschema --with rfc3339-validator --with rfc3986-validator python -I <script>`). CI does not check this yet.
3. **Version:**
   - Additive (a new optional field, parameter, operation or enum value consumers may skip): bump
     `info.version` **minor** (`1.0.0` → `1.1.0`).
   - Breaking (removing or renaming anything, a new required request input, a type or format change, a tighter
     constraint, a changed meaning): a new path version `/api/v2/...`, or a new event/view/schema version
     (`..._v2`, `.v2.schema.json`). `v1` is never edited in place. Say so in the PR with a superseding note.
   - Doc-only fixes: bump the patch version (project convention, not part of ADR-0008).
4. **Contract PR alone:** only `contracts/**` (and the ADR, if a decision changed). CI runs the `contracts`
   job. The owner merges it **before** any implementation PR that depends on it.
5. **Update the contract tests** in `services/commerce` (with the implementation PR):
   - every operation has at least one IT whose response body is validated against the contract (the
     operations-coverage test fails otherwise);
   - every constrained query/path parameter has a violating case in the parameter-violation test (400 +
     `validation-error` + an `errors[]` entry);
   - event payloads and import files are validated against their JSON Schemas.
   Tests read the contract from the classpath copy that the build makes of `contracts/**`. Never copy contract
   files by hand.
6. **Regenerate clients:** from increment 1.3 the storefront generates its TypeScript types from
   `contracts/commerce.yaml` (see `apps/storefront/CLAUDE.md` for the command once it exists). From 1.2 (seed
   import files) and 1.4 (events), the ai-service validates with `jsonschema` against `contracts/seed/` and
   `contracts/events/`. Regenerate and commit
   them in the PR that implements the change.
7. **Implement** against the merged contract, then run `task commerce:test` (and the affected client's tests).

## Checklist for the PR description

- [ ] `task contracts:lint` output (0 errors, 0 warnings)
- [ ] `info.version` (or the event/view/schema version) bumped, and whether the change is additive or breaking
- [ ] Consumers affected (storefront, ai-service indexer) and their follow-up issues
