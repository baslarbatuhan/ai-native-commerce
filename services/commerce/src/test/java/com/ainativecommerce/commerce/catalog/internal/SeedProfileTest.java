package com.ainativecommerce.commerce.catalog.internal;

import static org.assertj.core.api.Assertions.assertThat;

import java.io.IOException;
import java.nio.file.Path;
import java.util.Map;
import org.junit.jupiter.api.Test;
import org.springframework.boot.WebApplicationType;
import org.springframework.boot.context.properties.bind.Binder;
import org.springframework.boot.env.YamlPropertySourceLoader;
import org.springframework.core.env.MapPropertySource;
import org.springframework.core.env.StandardEnvironment;
import org.springframework.core.io.ClassPathResource;

/**
 * {@code application-seed.yaml} (the profile {@code task data:seed} runs, ADR-0010) binds a one-shot import of the
 * committed seed without a web server.
 */
class SeedProfileTest {

    @Test
    void bindsTheCommittedSeedWithoutAWebServerAndExitsAfterTheImport() throws IOException {
        Binder binder = Binder.get(seedProfileEnvironment());

        assertThat(binder.bind("spring.main.web-application-type", WebApplicationType.class)
                        .get())
                .isEqualTo(WebApplicationType.NONE);
        CatalogProperties.Import settings =
                binder.bind("anc.catalog", CatalogProperties.class).get().importSettings();
        assertThat(settings.exitAfterImport()).isTrue();
        assertThat(settings.location()).isEqualTo("file:../../data/seed/catalog.v1.json");
        assertThat(binder.bind("jdbc.includes", String[].class).get())
                .as("JDBC connection spans only, so the seed trace stays under Tempo's per-trace limit")
                .containsExactly("CONNECTION");
    }

    @Test
    void theDefaultLocationIsRelativeToTheServiceDirectory() {
        // spring-boot:run (and surefire) run in services/commerce; ../../data must be the repo's data project.
        Path dataProject = Path.of("../../data").toAbsolutePath().normalize();
        assertThat(dataProject.resolve("pyproject.toml")).isRegularFile();
        assertThat(Path.of("pom.xml")).isRegularFile();
    }

    @Test
    void ancSeedLocationOverridesTheLocation() throws IOException {
        StandardEnvironment environment = seedProfileEnvironment();
        environment
                .getPropertySources()
                .addFirst(new MapPropertySource(
                        "env", Map.of("ANC_SEED_LOCATION", "file:../../data/out/dry-run/catalog.v1.json")));

        assertThat(Binder.get(environment)
                        .bind("anc.catalog", CatalogProperties.class)
                        .get()
                        .importSettings()
                        .location())
                .isEqualTo("file:../../data/out/dry-run/catalog.v1.json");
    }

    /** The seed profile's file alone, without the machine's environment (ANC_SEED_LOCATION may be set there). */
    private static StandardEnvironment seedProfileEnvironment() throws IOException {
        StandardEnvironment environment = new StandardEnvironment();
        environment.getPropertySources().remove(StandardEnvironment.SYSTEM_ENVIRONMENT_PROPERTY_SOURCE_NAME);
        environment.getPropertySources().remove(StandardEnvironment.SYSTEM_PROPERTIES_PROPERTY_SOURCE_NAME);
        new YamlPropertySourceLoader()
                .load("application-seed.yaml", new ClassPathResource("application-seed.yaml"))
                .forEach(environment.getPropertySources()::addLast);
        return environment;
    }
}
