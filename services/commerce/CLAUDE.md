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

The Task wrappers (`task commerce:test`, `task commerce:run`, `task commerce:format`) do the same; see
`task --list`. ITs need Docker (Testcontainers). Maven is pinned in `.mvn/wrapper/maven-wrapper.properties`
(with a SHA-256). `mvnw` must keep its executable bit in git (`git update-index --chmod=+x mvnw`).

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
| `catalog.internal` | Entities, repositories, `Slugger`, change detection (`ProductContent`), validator, `OutboxProjector`, import-file reader and `ImportFileLoader`. Read path: `CatalogQueries` (public, read-only) with public read models (`ProductListItem`, `ProductDetails`, `CategoryTreeNode`) and `ProductSort`/`ProductFilter`; entities and repositories stay package-private or unchanged. |
| `catalog.web` | Controllers (`/api/v1/products`, `/api/v1/categories`), response DTOs, `ProblemDetailsAdvice` (RFC 9457 with the contract's problem types, `instance`, `traceId`) and `StrictParameterBinding` (strict `int`/`Integer`, `UUID` and sort editors). |

Cross-module calls go through a module's API types or through events. Synchronous `@EventListener` is for
work that must share the publisher's transaction (for example the outbox projection). Asynchronous
`@ApplicationModuleListener` comes once the Event Publication Registry is introduced (1.7).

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
- Dev data: `application-dev.yaml` imports `catalog/sample-catalog.json` (DummyJSON-derived, MIT; regenerate rather
  than hand-edit). `SampleCatalogIT` keeps the demo queries working.
- TDD where practical. Every new behaviour needs a unit test and at least one IT.
- Before claiming done, run the full `verify` and paste the summary.
