package com.ainativecommerce.commerce.catalog.internal;

import static org.assertj.core.api.Assertions.assertThat;

import java.util.Currency;
import org.junit.jupiter.api.Test;
import org.springframework.boot.test.context.runner.ApplicationContextRunner;

/** Binding of {@code anc.catalog.*}, including the one-shot import flag (ADR-0010). */
class CatalogPropertiesTest {

    private final ApplicationContextRunner runner =
            new ApplicationContextRunner().withUserConfiguration(CatalogConfiguration.class);

    @Test
    void defaultsToTryWithoutImportAndWithoutExit() {
        runner.run(context -> {
            CatalogProperties properties = context.getBean(CatalogProperties.class);
            assertThat(properties.currency()).isEqualTo(Currency.getInstance("TRY"));
            assertThat(properties.importSettings().location()).isNull();
            assertThat(properties.importSettings().exitAfterImport()).isFalse();
        });
    }

    @Test
    void bindsExitAfterImportWithALocation() {
        runner.withPropertyValues(
                        "anc.catalog.import.location=file:seed/catalog.v1.json",
                        "anc.catalog.import.exit-after-import=true")
                .run(context -> {
                    CatalogProperties.Import settings =
                            context.getBean(CatalogProperties.class).importSettings();
                    assertThat(settings.location()).isEqualTo("file:seed/catalog.v1.json");
                    assertThat(settings.exitAfterImport()).isTrue();
                });
    }

    @Test
    void exitAfterImportWithoutALocationFailsStartup() {
        for (String[] properties : new String[][] {
            {"anc.catalog.import.exit-after-import=true"},
            {"anc.catalog.import.exit-after-import=true", "anc.catalog.import.location="},
            {"anc.catalog.import.exit-after-import=true", "anc.catalog.import.location=   "}
        }) {
            runner.withPropertyValues(properties)
                    .run(context -> assertThat(context)
                            .as(String.join(", ", properties))
                            .hasFailed()
                            .getFailure()
                            .rootCause()
                            .isInstanceOf(IllegalArgumentException.class)
                            .hasMessageContaining("exit-after-import requires anc.catalog.import.location"));
        }
    }

    @Test
    void aBlankLocationWithoutExitIsAllowed() {
        runner.withPropertyValues("anc.catalog.import.location=", "anc.catalog.import.exit-after-import=false")
                .run(context -> assertThat(context).hasNotFailed());
    }
}
