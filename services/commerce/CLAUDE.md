# services/commerce

Spring Boot 4.2 + Spring Modulith 2.2 modular monolith on Java 25 (ADR-0001, ADR-0002). Owns the `commerce`
schema. Read the repo-root `CLAUDE.md` first; this file adds the service's commands and conventions.
The step-by-step recipe for module work (layout, events, migrations, outbox, endpoints, tests) is the
`spring-module` skill (`.claude/skills/spring-module/SKILL.md`).

## Commands

Always run Maven through the wrapper **and through mise**, so Java 25 is used. The machine's global Java 21 is
earlier on `PATH`. Run these from `services/commerce`:

| What | Windows | Linux/macOS |
|---|---|---|
| Everything (unit + ITs + Spotless check) | `mise exec -- cmd /c mvnw.cmd -q verify` | `mise exec -- ./mvnw -q verify` |
| Unit tests only (`*Test`, `*Tests`) | `mise exec -- cmd /c mvnw.cmd -q test` | `mise exec -- ./mvnw -q test` |
| One IT | `mise exec -- cmd /c mvnw.cmd verify -Dit.test=CatalogImportIT -Dtest=none -Dsurefire.failIfNoSpecifiedTests=false` | same with `./mvnw` |
| Format | `mise exec -- cmd /c mvnw.cmd spotless:apply` | `mise exec -- ./mvnw spotless:apply` |
| Compile diagnostics (no LSP) | `mise exec -- cmd /c mvnw.cmd -q compile` | `mise exec -- ./mvnw -q compile` |
| Run (dev deps from `task dev`) | `mise exec -- cmd /c mvnw.cmd spring-boot:run -Dspring-boot.run.profiles=dev` | same with `./mvnw` |
| Seed the dev DB once (one-shot, exits) | `task data:seed` (validates `data/seed/`, then `spring-boot:run` with profile `seed`) | same |

The Task wrappers (`task commerce:test`, `task commerce:run`, `task commerce:format`, `task data:seed`) do the
same; see `task --list`. Port 8080 may be taken: set `SERVER_PORT` (PowerShell `$env:SERVER_PORT=8082`).
`-Dit.test=...` filters both failsafe executions (see Tests): a filter that names an IT of one execution runs zero
tests in the other (not a failure); a filter that matches no IT fails the build. ITs need Docker (Testcontainers).
Maven is pinned in `.mvn/wrapper/maven-wrapper.properties` (with a SHA-256). `mvnw` must keep its executable bit
in git (`git update-index --chmod=+x mvnw`).

## Contract first

- `contracts/` at the repo root is the source of truth. The build copies it onto the classpath as `contracts/**`
  (see `pom.xml` `<resources>`). Never copy contract files by hand, and never edit them from this service. A
  contract change ships in its own PR first (ADR-0008, `api-contract` skill).
- The JSON Schemas are enforced in code and tests through `ContractSchema` (networknt, Draft 2020-12, format
  assertions on): the import file (`contracts/seed/catalog-import.v1.schema.json`) and the outbox payload
  (`contracts/events/catalog.product.upserted.v1.schema.json`).
- The outbox table and the `commerce.catalog_events_v1` view must match `contracts/events/catalog_events_v1.md`.
  `OutboxViewContractIT` compares them. A breaking change needs a new `_v2` view in a new migration.

## Package layout (root package `com.ainativecommerce.commerce`)

Each direct sub-package is a Modulith application module. Only a module's **base package** is its API. Its
sub-packages (`internal`, `web`) are private to it. `ModularityTests` runs `ApplicationModules.verify()` and must
stay green.

| Package | Role |
|---|---|
| `CommerceApplication` | `@Modulithic(sharedModules = {"shared", "outbox"})`. Root package also holds cross-cutting wiring (`OpenTelemetryAppenderInitializer`). |
| `shared` | Value types only: `Money` (with Jackson 3 (de)serializer), `LocalizedText`, `LocalizedTextList`, `UuidV7`. Shared module. |
| `outbox` | API: `OutboxAppender`, `OutboxMessage`, `TraceParents`. `outbox.internal`: JDBC implementation. Shared module. |
| `catalog` | API: `CatalogImport`, import commands (`CatalogImportBatch`, `CategoryImport`, `ProductImport`, ...), `ProductUpserted`. |
| `catalog.internal` | Entities, repositories, `Slugger`, change detection (`ProductContent`), validator, `OutboxProjector`, import-file reader, `ImportFileLoader` and `ExitAfterImport` (one-shot seed mode). Read path: `CatalogQueries` (public, read-only) with public read models (`ProductListItem`, `ProductDetails`, `CategoryTreeNode`) and `ProductSort`/`ProductFilter`; entities and repositories stay package-private or unchanged. |
| `catalog.web` | Controllers (`/api/v1/products`, `/api/v1/categories`), response DTOs, `ProblemDetailsAdvice` (RFC 9457 with the contract's problem types, `instance`, `traceId`) and `StrictParameterBinding` (strict `int`/`Integer`, `UUID` and sort editors). |

Cross-module calls go through a module's API types or through events. Synchronous `@EventListener` is for
work that must share the publisher's transaction (for example the outbox projection). Asynchronous
`@ApplicationModuleListener` comes once the Event Publication Registry is introduced (1.7).

**`Slugger` has a Python port** in `data/src/anc_data/slugs.py` (the seed validator checks category slugs with it,
ADR-0010). Change both together and copy new golden cases from `SluggerTest` into `data/tests/test_slugs.py`.

## Catalog import and seed mode (ADR-0004, ADR-0010)

- `anc.catalog.import.location` (any Spring resource location; blank or unset = no import) makes
  `ImportFileLoader` import that file at startup inside a `catalog.import` observation. An invalid file fails
  startup and writes nothing; a re-import writes nothing.
- `anc.catalog.import.exit-after-import=true` is the one-shot mode: `ExitAfterImport` listens for
  `ApplicationReadyEvent` (published after every runner, so after the import's observation has stopped) and calls
  `SpringApplication.exit(context)`, so `main` returns and the JVM exits 0. A failed import never reaches the ready
  event (non-zero exit). The flag without a location fails startup while binding `CatalogProperties`
  ("exit-after-import requires anc.catalog.import.location"), and the listener refuses to exit 0 unless the loader
  reported a completed import. Do not close the context inside an `ApplicationRunner`.
- Profile `seed` (`application-seed.yaml`, run by `task data:seed`): no web server,
  `location=${ANC_SEED_LOCATION:file:../../data/seed/catalog.v1.json}` (relative to `services/commerce`, the
  `spring-boot:run` working directory), `exit-after-import=true`, and `jdbc.includes=CONNECTION`. The seed import is
  one trace; with every JDBC observation (~8 spans per product) it exceeds Tempo's per-trace limit and loses its
  root span, while connection spans keep it at ~2 spans per product (~4,000 for the 2,000-product seed).
- Profile `dev` imports nothing. The dev catalog is the ABO seed (`task data:seed` once against `task dev`); a DB
  that still holds the 1.1 sample gets `task dev:reset` first.

## Persistence

- Flyway migrations live in `src/main/resources/db/migration`, named `V<n>__<module>_<desc>.sql`. There is one
  global version sequence for all modules. **Never edit an applied migration**: add a new one.
- Everything lives in schema `commerce` (`spring.flyway.schemas`, `hibernate.default_schema`). JPA runs with
  `ddl-auto=validate` and `open-in-view=false`.
- Ids are UUIDv7, generated in Java (`UuidV7`). Entities use a wrapper `Long @Version`, so Spring Data treats a
  `null` version as new (persist). The `version()` accessor must therefore never throw.
- Explicit fetch plans: entities reference other aggregates by id (no lazy associations). Load what you need with
  a repository query.
- JSON columns use `@JdbcTypeCode(SqlTypes.JSON)` with Hibernate's **Jackson 3** format mapper
  (`hibernate.type.json_format_mapper=jackson3`). `text[]` maps to `String[]`. `char(3)` maps to
  `@JdbcTypeCode(SqlTypes.CHAR)`.
- Timestamps are truncated to microseconds before they are stored (Postgres precision), so in-memory values and
  stored values compare equal.

## Outbox (ADR-0004)

`OutboxAppender.append` must run inside the caller's transaction (`Propagation.MANDATORY`). Postgres fills `id`,
`tx_id`, `event_id` and `occurred_at` from the column defaults. A product create or content change goes through
these steps: `saveAndFlush` (bumps `@Version`), publish `ProductUpserted`, then `OutboxProjector` (a synchronous
listener with the highest precedence) appends one `catalog.product.upserted` row. An upsert with equal content
writes nothing.

The outbox is append-only and replayed, so an invalid payload would be a poison event forever. There are two guards:
`CatalogImportValidator` validates every caller's input against `catalog-import.v1.schema.json`, whatever the
entry point. `OutboxProjector` validates the exact JSON it appends against `catalog.product.upserted.v1.schema.json`
and fails the transaction on a violation. Value types serialized into payloads must expose only their contract
members. Jackson picks up `isX()`/`getX()` methods as extra properties.

## Observability (ADR-0007)

`spring-boot-starter-opentelemetry` handles traces and metrics over OTLP. The OTel Logback appender
(`logback-spring.xml` + `OpenTelemetryAppenderInitializer`) handles logs. `datasource-micrometer` adds JDBC spans
(no parameter values), and `spring-modulith-observability-core` adds module spans. Wrap any new entry point that
is not an HTTP request (runners, schedulers) in an `Observation`, as `ImportFileLoader` does. The JDBC connection
observation is a span too, so outbox rows always carry a `trace_parent`. Tests run with profile `test`, which turns
off OTLP export.

## Tests

- `*Test` / `*Tests`: unit tests (surefire). `*IT`: integration tests (failsafe) on Testcontainers
  `pgvector/pgvector:0.8.7-pg18`. One container is shared per JVM (`TestcontainersConfiguration`).
- Full-app ITs use `@CommerceIntegrationTest`. Module ITs use `@ApplicationModuleTest` +
  `@Import(TestcontainersConfiguration.class)` + `@ActiveProfiles("test")`, with `AssertablePublishedEvents` /
  `Scenario` from Modulith.
- The database is shared between ITs, so test data must be unique per test (`TestProducts.token()`). Read events
  the way consumers do: through the `catalog_events_v1` view (`CatalogEventsView`).
- REST: `MockMvcTester` + `ContractClient`, which validates every response against `contracts/commerce.yaml`
  (`ContractValidation`, OpenAPI 3.1 dialect). `OperationsCoverageIT` fails for an operation/status without a
  request, `ParameterViolationIT` for a constrained parameter without a violating case (ADR-0008).
- Failsafe has two executions, each in its own JVM. `default` runs the shared-context ITs. `standalone-app` runs ITs
  tagged `@Tag("standalone-app")` that call `SpringApplication.run` themselves (`ImportFileLoaderExitIT`): Modulith's
  `ModuleEntryInterceptor` caches the first context's `ObservationRegistry` statically, so a self-started context
  must never share a JVM with the cached test contexts. Such ITs own their Postgres container (a container bean is
  stopped when the closed context destroys its beans) and pass `spring.datasource.*` as arguments. Both executions
  write one merged `failsafe-summary.xml`, checked by the single `verify` goal; `maven-clean-plugin` deletes it at
  `pre-integration-test` so no earlier build's results are merged in.
- Fixtures: `catalog/sample-catalog.json` (the 1.1 dev sample, DummyJSON-derived, MIT; regenerate rather than
  hand-edit; `SampleCatalogIT`) and `catalog/test-catalog.json`. `CommittedSeedImportIT` imports the committed seed
  (failsafe system property `anc.seed.file`) twice and is skipped by an assumption while the file is missing. The
  shared IT database holds all of these catalogs, so seed assertions are scoped to the seed's keys and SKUs.
  Build `file:` locations with `Path.toUri()` (Windows-safe).
- TDD where practical. Every new behaviour needs a unit test and at least one IT.
- Before claiming done, run the full `verify` and paste the summary.
