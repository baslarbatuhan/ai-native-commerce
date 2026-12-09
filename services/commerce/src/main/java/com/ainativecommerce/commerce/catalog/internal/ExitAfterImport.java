package com.ainativecommerce.commerce.catalog.internal;

import com.ainativecommerce.commerce.catalog.ImportReport;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.boot.SpringApplication;
import org.springframework.boot.context.event.ApplicationReadyEvent;
import org.springframework.context.event.EventListener;
import org.springframework.core.Ordered;
import org.springframework.core.annotation.Order;
import org.springframework.stereotype.Component;

/**
 * One-shot import ({@code anc.catalog.import.exit-after-import=true}, the {@code seed} profile, ADR-0010): closes the
 * application once it is ready, so {@code main} returns and the JVM exits 0.
 *
 * <p>{@link ApplicationReadyEvent} is published after every runner, so the startup import, and with it the
 * {@code catalog.import} observation, has finished by then. Closing the context flushes logs and spans. A failed
 * import never gets here: the runner's exception fails startup (non-zero exit, no ready event). This listener closes
 * the context only after {@link ImportFileLoader} reported a completed import; anything else fails startup instead of
 * exiting 0. {@link CatalogProperties.Import} already rejects the flag without a location (which disables the
 * loader), so this second check guards against a loader that silently did not run.
 */
@Component
class ExitAfterImport {

    private static final Logger log = LoggerFactory.getLogger(ExitAfterImport.class);

    private final boolean enabled;
    private final ObjectProvider<ImportFileLoader> loader;

    ExitAfterImport(CatalogProperties properties, ObjectProvider<ImportFileLoader> loader) {
        this.enabled = properties.importSettings().exitAfterImport();
        this.loader = loader;
    }

    /** Runs at the lowest precedence; ready listeners must not depend on the context after it. */
    @EventListener
    @Order(Ordered.LOWEST_PRECEDENCE)
    void onApplicationReady(ApplicationReadyEvent event) {
        if (!enabled) {
            return;
        }
        ImportFileLoader importLoader = loader.getIfAvailable();
        ImportReport report =
                importLoader == null ? null : importLoader.completedImport().orElse(null);
        if (report == null) {
            throw new IllegalStateException(
                    "anc.catalog.import.exit-after-import is set, but no catalog import completed at startup");
        }
        log.atInfo()
                .addKeyValue("productsCreated", report.productsCreated())
                .addKeyValue("productsUpdated", report.productsUpdated())
                .addKeyValue("productsUnchanged", report.productsUnchanged())
                .log("Catalog import completed; closing the application (anc.catalog.import.exit-after-import)");
        int exitCode = SpringApplication.exit(event.getApplicationContext());
        if (exitCode != 0) {
            throw new IllegalStateException(
                    "Closing the application after the catalog import failed (exit code " + exitCode + ")");
        }
    }
}
