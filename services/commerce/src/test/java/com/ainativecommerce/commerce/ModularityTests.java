package com.ainativecommerce.commerce;

import static org.assertj.core.api.Assertions.assertThat;

import org.junit.jupiter.api.Test;
import org.springframework.modulith.core.ApplicationModule;
import org.springframework.modulith.core.ApplicationModules;

/** Verifies the Modulith structure: no cycles, cross-module access through API packages only. */
class ModularityTests {

    private final ApplicationModules modules = ApplicationModules.of(CommerceApplication.class);

    @Test
    void verifiesModuleStructure() {
        modules.verify();
    }

    @Test
    void detectsTheExpectedModules() {
        assertThat(modules.stream().map(ApplicationModule::getIdentifier).map(Object::toString))
                .containsExactlyInAnyOrder("catalog", "outbox", "shared");
    }

    @Test
    void sharedModulesAreOutboxAndShared() {
        assertThat(modules.getSharedModules().stream()
                        .map(ApplicationModule::getIdentifier)
                        .map(Object::toString))
                .containsExactlyInAnyOrder("outbox", "shared");
    }
}
