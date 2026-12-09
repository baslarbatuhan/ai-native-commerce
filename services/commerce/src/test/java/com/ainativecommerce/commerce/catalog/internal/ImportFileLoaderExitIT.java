package com.ainativecommerce.commerce.catalog.internal;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import com.ainativecommerce.commerce.CommerceApplication;
import com.ainativecommerce.commerce.TestcontainersConfiguration;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.concurrent.CopyOnWriteArrayList;
import org.junit.jupiter.api.AfterAll;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Tag;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import org.springframework.boot.ExitCodeEvent;
import org.springframework.boot.SpringApplication;
import org.springframework.context.ApplicationListener;
import org.springframework.context.ConfigurableApplicationContext;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.jdbc.datasource.DriverManagerDataSource;
import org.testcontainers.postgresql.PostgreSQLContainer;

/**
 * The one-shot import ({@code anc.catalog.import.exit-after-import}, ADR-0010) as {@code main} runs it:
 * {@link SpringApplication#run} returns a <b>closed</b> context after the import (so {@code main} returns and the JVM
 * exits 0), keeps it open without the flag, and fails startup (non-zero exit) for an invalid file or a flag without a
 * location.
 *
 * <p>Each case starts its own application, so this class runs in its own failsafe execution and JVM (tag
 * {@code standalone-app}, see {@code pom.xml}): Spring Modulith's {@code ModuleEntryInterceptor} caches the first
 * context's {@code ObservationRegistry} statically, which must not leak into the shared-context ITs. It also owns its
 * Postgres container: a container declared as a bean would be stopped when the closed context destroys its beans.
 */
@Tag("standalone-app")
class ImportFileLoaderExitIT {

    private static final PostgreSQLContainer POSTGRES = new PostgreSQLContainer(TestcontainersConfiguration.IMAGE);

    @TempDir
    static Path files;

    private static JdbcClient jdbc;

    private final List<Integer> exitCodeEvents = new CopyOnWriteArrayList<>();

    @BeforeAll
    static void startPostgres() {
        POSTGRES.start();
        jdbc = JdbcClient.create(
                new DriverManagerDataSource(POSTGRES.getJdbcUrl(), POSTGRES.getUsername(), POSTGRES.getPassword()));
    }

    @AfterAll
    static void stopPostgres() {
        POSTGRES.stop();
    }

    @Test
    void withTheFlagTheImportRunsAndTheContextIsClosed() throws IOException {
        String token = TestProducts.token();

        ConfigurableApplicationContext context =
                run("--anc.catalog.import.exit-after-import=true", "--anc.catalog.import.location=" + catalog(token));

        assertThat(context.isActive())
                .as("the context is closed, so main() returns and the JVM exits")
                .isFalse();
        assertThat(exitCodeEvents)
                .as("SpringApplication.exit published no non-zero exit code")
                .isEmpty();
        assertThat(productCount(token)).isEqualTo(2);
        assertThat(eventCount(token)).as("one outbox row per product").isEqualTo(2);
    }

    @Test
    void withoutTheFlagTheImportRunsAndTheContextStaysActive() throws IOException {
        String token = TestProducts.token();

        try (ConfigurableApplicationContext context = run(
                "--anc.catalog.import.exit-after-import=false", "--anc.catalog.import.location=" + catalog(token))) {
            assertThat(context.isActive()).isTrue();
            assertThat(productCount(token)).isEqualTo(2);
        }
    }

    @Test
    void anInvalidFileFailsStartupAndWritesNothing() throws IOException {
        String token = TestProducts.token();
        String invalid = catalog(token, "USD"); // ADR-0006: TRY only

        assertThatThrownBy(() ->
                        run("--anc.catalog.import.exit-after-import=true", "--anc.catalog.import.location=" + invalid))
                .hasStackTraceContaining("USD");
        assertThat(productCount(token)).isZero();
        assertThat(jdbc.sql("SELECT count(*) FROM commerce.category WHERE key = :key")
                        .param("key", "exit-" + token)
                        .query(Long.class)
                        .single())
                .isZero();
    }

    @Test
    void withTheFlagAndABlankLocationStartupFails() {
        assertThatThrownBy(() -> run("--anc.catalog.import.exit-after-import=true", "--anc.catalog.import.location="))
                .rootCause()
                .hasMessageContaining("exit-after-import requires anc.catalog.import.location");
        assertThat(exitCodeEvents).isEmpty();
    }

    @Test
    void withTheFlagAndNoLocationPropertyStartupFails() {
        assertThatThrownBy(() -> run("--anc.catalog.import.exit-after-import=true"))
                .rootCause()
                .hasMessageContaining("exit-after-import requires anc.catalog.import.location");
        assertThat(exitCodeEvents).isEmpty();
    }

    /** Runs the application the way {@code main} does, without a web server and without OTLP export. */
    private ConfigurableApplicationContext run(String... properties) {
        SpringApplication application = new SpringApplication(CommerceApplication.class);
        application.setRegisterShutdownHook(false);
        application.setAdditionalProfiles("test");
        application.addListeners((ApplicationListener<ExitCodeEvent>) event -> exitCodeEvents.add(event.getExitCode()));
        List<String> args = new ArrayList<>(List.of(
                "--spring.main.web-application-type=none",
                "--spring.datasource.url=" + POSTGRES.getJdbcUrl(),
                "--spring.datasource.username=" + POSTGRES.getUsername(),
                "--spring.datasource.password=" + POSTGRES.getPassword()));
        args.addAll(List.of(properties));
        return application.run(args.toArray(String[]::new));
    }

    private static String catalog(String token) throws IOException {
        return catalog(token, "TRY");
    }

    /**
     * A two-product catalog whose keys, names and SKUs contain {@code token}, written to a temp file. Returns its
     * location as a {@code file:} URI ({@link Path#toUri()}, which is also correct on Windows).
     */
    private static String catalog(String token, String secondCurrency) throws IOException {
        String sku = token.toUpperCase(Locale.ROOT);
        String json = """
                {
                  "formatVersion": 1,
                  "categories": [
                    { "key": "exit-%1$s", "name": { "en": "Exit %1$s", "tr": "Çıkış %1$s" } }
                  ],
                  "products": [
                    {
                      "sku": "%2$sA",
                      "categoryKey": "exit-%1$s",
                      "name": { "en": "Exit Product A", "tr": "Çıkış Ürünü A" },
                      "price": { "amount": "199.90", "currency": "TRY" },
                      "stockQuantity": 1
                    },
                    {
                      "sku": "%2$sB",
                      "categoryKey": "exit-%1$s",
                      "name": { "en": "Exit Product B", "tr": "Çıkış Ürünü B" },
                      "price": { "amount": "299.90", "currency": "%3$s" },
                      "stockQuantity": 2
                    }
                  ]
                }
                """.formatted(token, sku, secondCurrency);
        Path file = files.resolve(token + ".json");
        Files.writeString(file, json, StandardCharsets.UTF_8);
        return file.toUri().toString();
    }

    private static long productCount(String token) {
        return jdbc.sql("SELECT count(*) FROM commerce.product WHERE sku LIKE :prefix")
                .param("prefix", token.toUpperCase(Locale.ROOT) + "%")
                .query(Long.class)
                .single();
    }

    private static long eventCount(String token) {
        return jdbc.sql("SELECT count(*) FROM commerce.catalog_events_v1 WHERE payload ->> 'sku' LIKE :prefix")
                .param("prefix", token.toUpperCase(Locale.ROOT) + "%")
                .query(Long.class)
                .single();
    }
}
