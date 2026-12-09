package com.ainativecommerce.commerce.catalog.internal;

import org.springframework.context.annotation.Condition;
import org.springframework.context.annotation.ConditionContext;
import org.springframework.core.type.AnnotatedTypeMetadata;
import org.springframework.util.StringUtils;

/**
 * Matches when {@code anc.catalog.import.location} has text. Unlike {@code @ConditionalOnProperty}, a blank value
 * ({@code anc.catalog.import.location=}, e.g. to switch a profile's import off) also disables the loader.
 */
class ImportLocationCondition implements Condition {

    static final String PROPERTY = "anc.catalog.import.location";

    @Override
    public boolean matches(ConditionContext context, AnnotatedTypeMetadata metadata) {
        return StringUtils.hasText(context.getEnvironment().getProperty(PROPERTY));
    }
}
