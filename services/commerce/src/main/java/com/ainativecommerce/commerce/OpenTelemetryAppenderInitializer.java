package com.ainativecommerce.commerce;

import io.opentelemetry.api.OpenTelemetry;
import io.opentelemetry.instrumentation.logback.appender.v1_0.OpenTelemetryAppender;
import org.springframework.beans.factory.InitializingBean;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.stereotype.Component;

/**
 * Connects the {@code OTEL} Logback appender declared in {@code logback-spring.xml} to the OpenTelemetry SDK that
 * Spring Boot auto-configures, so log records are exported over OTLP with the active trace context (ADR-0007).
 */
@Component
class OpenTelemetryAppenderInitializer implements InitializingBean {

    private final ObjectProvider<OpenTelemetry> openTelemetry;

    OpenTelemetryAppenderInitializer(ObjectProvider<OpenTelemetry> openTelemetry) {
        this.openTelemetry = openTelemetry;
    }

    @Override
    public void afterPropertiesSet() {
        openTelemetry.ifAvailable(OpenTelemetryAppender::install);
    }
}
