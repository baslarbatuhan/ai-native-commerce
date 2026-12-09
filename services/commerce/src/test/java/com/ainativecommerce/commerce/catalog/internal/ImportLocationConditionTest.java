package com.ainativecommerce.commerce.catalog.internal;

import static org.assertj.core.api.Assertions.assertThat;

import org.junit.jupiter.api.Test;
import org.springframework.boot.test.context.runner.ApplicationContextRunner;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Conditional;
import org.springframework.context.annotation.Configuration;

/** The startup loader is active only when {@code anc.catalog.import.location} has text. */
class ImportLocationConditionTest {

    private final ApplicationContextRunner runner = new ApplicationContextRunner().withUserConfiguration(Probe.class);

    @Configuration(proxyBeanMethods = false)
    static class Probe {
        @Bean
        @Conditional(ImportLocationCondition.class)
        String loaderStandIn() {
            return "loader";
        }
    }

    @Test
    void unsetLocationDisablesTheLoader() {
        runner.run(context -> assertThat(context).doesNotHaveBean("loaderStandIn"));
    }

    @Test
    void blankLocationDisablesTheLoader() {
        runner.withPropertyValues("anc.catalog.import.location=")
                .run(context -> assertThat(context).doesNotHaveBean("loaderStandIn"));
        runner.withPropertyValues("anc.catalog.import.location=   ")
                .run(context -> assertThat(context).doesNotHaveBean("loaderStandIn"));
    }

    @Test
    void aLocationEnablesTheLoader() {
        runner.withPropertyValues("anc.catalog.import.location=classpath:catalog/test-catalog.json")
                .run(context -> assertThat(context).hasBean("loaderStandIn"));
    }
}
