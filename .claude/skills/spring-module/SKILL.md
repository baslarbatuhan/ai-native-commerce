---
name: spring-module
description: Add or change a Spring Modulith application module in services/commerce (catalog, cart, order, payment, customer) - package layout (API vs internal/web), module events and listeners, Flyway migrations, the transactional outbox, REST endpoints with problem details, observability and the test set (verify(), module tests, contract ITs). Use before creating a module, a cross-module call or event, a migration, an outbox event or an endpoint in the commerce service.
---

# Working on a commerce module (Spring Boot 4.2, Spring Modulith 2.2)

Read `services/commerce/CLAUDE.md` first (commands, persistence and test conventions). This skill is the recipe;
that file is the reference. Verify every Spring Boot 4 / Modulith / Jackson 3 API you have not used in this
session with Context7: Boot 2/3-era memory is often wrong (packages moved, `TestRestTemplate` is deprecated).

## 1. Package layout

Root package `com.ainativecommerce.commerce`. Each **direct** sub-package is an application module.

| Package | Visibility | Holds |
|---|---|---|
| `<module>` (base package) | the module's **API**, usable by other modules | interfaces such as `CatalogImport`, commands/records, published events (`ProductUpserted`), enums |
| `<module>.internal` | private to the module | entities, repositories (package-private), services, listeners, read models |
| `<module>.web` | private to the module | controllers, response DTOs, problem handling |
| `shared`, `outbox` | shared modules (`@Modulithic(sharedModules = ...)`) | value types (`Money`, `LocalizedText`), the outbox port |

Rules:
- Another module may only use your **base package** types (or a `@NamedInterface`). `catalog.web` may use
  `catalog.internal` (same module): expose a **public query/service class** there instead of widening entities or
  repositories. Example: `CatalogQueries` (public, `@Transactional(readOnly = true)`) returns public read models
  (`ProductListItem`, `ProductDetails`, `CategoryTreeNode`); repositories stay package-private.
- Entities reference other aggregates **by id**, never through JPA associations. Load what a use case needs with
  explicit repository queries (explicit fetch plan). `open-in-view` is off.
- A new module means: a new direct sub-package, the expected module list in `ModularityTests`, and
  `task commerce:test` green (`ApplicationModules.verify()`: no cycles, no access to another module's internals).

## 2. Talking to other modules

- **Same transaction** (the work must commit or roll back with the caller, e.g. the outbox projection): publish a
  Spring event and handle it with a synchronous `@EventListener` (see `OutboxProjector`, `@Order(HIGHEST_PRECEDENCE)`).
- **Asynchronous, after commit** (the default between modules): `@ApplicationModuleListener` (= `@Async` +
  `@Transactional(REQUIRES_NEW)` + `@TransactionalEventListener`). Only once the Event Publication Registry
  exists (planned for 1.7, `spring-modulith-starter-jpa`); before that an async listener can lose events on a crash.
- **Direct call**: through the other module's API interface only. No calls into `..internal..`.
- **Other services** (ai-service, search): never synchronously from a transaction. Write an outbox event (section 4).

## 3. Persistence (Flyway, JPA)

- New file `src/main/resources/db/migration/V<n>__<module>_<desc>.sql` with the next free `<n>` (one global
  sequence for all modules), e.g. `V3__cart_schema.sql`. **Never edit an applied migration**; add a new one.
- Schema `commerce` only: qualify every name (`commerce.cart`), including native queries.
- Ids: UUIDv7 from `UuidV7.generate()`, `uuid` columns with `DEFAULT uuidv7()`. Wrapper `Long @Version` whose
  accessor never throws. Timestamps truncated to microseconds. JSON columns: `@JdbcTypeCode(SqlTypes.JSON)`
  (Jackson 3 format mapper). Money: `NUMERIC(12,2)` + `char(3)` and the `Money` value type (ADR-0006).
- Localized text: `<field>_en` / `<field>_tr` columns with ICU collations (`en-x-icu`, `tr-x-icu`) when sorted
  (ADR-0005). Never `toLowerCase()`/`toUpperCase()` without `Locale.ROOT`: the dev machine's default locale is
  Turkish (`I` becomes `ı`).
- Sort/paging: give every sort a unique tie-break (`id`) and back it with an index in the same direction.
  Arrays (`uuid[]`) use GIN indexes and `@>` in native queries (`path @> ARRAY[:id]::uuid[]`).

## 4. Transactional outbox (ADR-0004)

Cross-service data never leaves through a direct call. To publish an event for another service:
1. Contract first: `contracts/events/<type>.v<N>.schema.json` (+ view doc) in its own PR (`api-contract` skill).
2. Inside the write transaction, call `OutboxAppender.append(OutboxMessage)` (it is `Propagation.MANDATORY`),
   usually from a synchronous listener of your domain event. Include `TraceParents` from the current span.
3. Validate the exact payload JSON against its schema before appending (`ContractSchema.load(...)`); an invalid
   row would be replayed forever. Value types in payloads must expose only contract members (no `isX()`/`getX()`).
4. Tests: payload unit test (schema-valid **and** no undeclared members at any depth, see
   `ProductUpsertedPayloadV1Test`), an IT reading the row through the consumer view, and a rollback IT.

## 5. REST endpoints (contract first, ADR-0008)

1. The operation must already be merged in `contracts/commerce.yaml` (`api-contract` skill).
2. Controller in `<module>.web`, package-private, `@RestController`. Response DTOs are records with
   `@JsonInclude(NON_NULL)` (optional members are omitted, never `null`); reuse `Money`, `LocalizedText`.
3. Parameter constraints mirror the contract with Bean Validation annotations directly on `@RequestParam` /
   `@PathVariable` (`@Min`, `@Max`, `@Pattern`, `@Size`). Spring MVC's built-in method validation raises
   `HandlerMethodValidationException`. **Do not** put `@Validated` on the controller (that switches to AOP and
   `ConstraintViolationException`). Cross-parameter rules throw `InvalidParametersException`.
4. Typed parameters (`int`/`Integer`, `UUID`, enums) are converted by the custom editors in
   `StrictParameterBinding` (`@InitBinder`). A new parameter type needs an editor there: Spring's defaults are
   lenient (`NumberUtils` accepts `0x64`, `#10`, `+1`, `1 0`; `UUIDEditor` accepts `1-2-3-4-5`). Do not use
   `Converter` beans for strictness: when a converter fails, Spring falls back to those default editors. In
   `ParameterViolationIT`, write violating values percent-encoded (`%2B1`): a raw `+` in a query is a space.
5. Errors: `ProblemDetailsAdvice` renders RFC 9457 problems with the contract types (`validation-error` with
   `errors[]`, `not-found`, `internal-error`), `instance` = request path and `traceId`. Throw an
   `ErrorResponseException` subclass for domain "not found" cases (see `ProductNotFoundException`). When a second
   module gets endpoints, move the advice and binding to a shared web package instead of copying them.

## 6. Observability (ADR-0007)

- HTTP server spans, JDBC spans (`datasource-micrometer`) and Modulith module spans
  (`Catalog > ProductController.listProducts(..)`) are automatic. Nothing to add per endpoint.
- Wrap any **non-HTTP** entry point (runners, schedulers, listeners started outside a request) in an
  `Observation` (see `ImportFileLoader`), so its spans and outbox rows carry a trace.
- Logs: SLF4J fluent API with key-value pairs (`log.atInfo().addKeyValue("sku", sku).log(...)`); the OTel
  appender exports them to Loki with trace and span ids. Never log secrets or full payloads.
- Check in Grafana (`task dev`, `task commerce:run`, http://localhost:3001): Tempo `{resource.service.name="commerce"}`,
  Loki `{service_name="commerce"}`, metric `http_server_request_duration_seconds_count{service_name="commerce"}`.

## 7. Tests (every new behaviour: a unit test and at least one IT)

| Kind | Naming / setup | Use for |
|---|---|---|
| Unit | `*Test`, no Spring context | value types, mapping, pure logic (`CategoryTrees`), editors |
| Structure | `ModularityTests` | `ApplicationModules.verify()` and the module list |
| Module IT | `*IT`, `@ApplicationModuleTest` + `@Import(TestcontainersConfiguration.class)` + `@ActiveProfiles("test")` | a module alone; `AssertablePublishedEvents`, `Scenario` (`publish`/`stimulate` ... `andWaitForEventOfType`) |
| App IT | `*IT`, `@CommerceIntegrationTest` (+ `@AutoConfigureMockMvc` for HTTP) | full flows against the shared Testcontainers Postgres |
| Standalone IT | `*IT` + `@Tag("standalone-app")`; its own static `PostgreSQLContainer(TestcontainersConfiguration.IMAGE)` started in `@BeforeAll`; `SpringApplication.run` with the datasource passed as `--spring.datasource.*` args, `--spring.main.web-application-type=none` and profile `test`; runs in the separate `standalone-app` failsafe execution (own JVM), see `ImportFileLoaderExitIT` | startup/shutdown behaviour of the application itself (runners, exit codes, startup failures) |

- The database is shared by all ITs in a JVM: make data unique (`TestProducts.token()`) and filter by it.
- Never call `SpringApplication.run` from an untagged IT: Modulith's `ModuleEntryInterceptor` caches the first
  context's `ObservationRegistry` statically. `-Dit.test=X` filters both executions.
- HTTP ITs: `MockMvcTester` (`org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc`), not
  `TestRestTemplate`. Call through `ContractClient`, which validates every response against `commerce.yaml`
  (`ContractValidation`, networknt OpenAPI 3.1 dialect). Read bodies as bytes (`getContentAsByteArray()`): the
  string variant decodes ISO-8859-1.
- New operation or status: `OperationsCoverageIT` fails until it has a request for it. New constrained parameter:
  `ParameterViolationIT` fails until it has a violating value for each constraint keyword.
- Tracing: register an `InMemorySpanExporter` behind a `SimpleSpanProcessor` bean (Boot adds every
  `SpanProcessor` bean to the tracer provider). Modulith's `ModuleEntryInterceptor` caches the first context's
  `ObservationRegistry` in a static map, so with several cached test contexts the module span may be missing from
  your exporter; do not assert on it (see `TracingIT`).

## Done checklist

- [ ] `task commerce:test` green (unit + ITs + Spotless); `ModularityTests` green
- [ ] Contract merged first; every operation/status and parameter constraint covered by the contract ITs
- [ ] Migration added (none edited); schema `commerce` only
- [ ] Spans and logs visible in Grafana for the new entry point
- [ ] `services/commerce/CLAUDE.md` updated if a convention changed
