package com.ainativecommerce.commerce.catalog.internal;

import com.ainativecommerce.commerce.catalog.CatalogImport;
import com.ainativecommerce.commerce.catalog.CatalogImportBatch;
import com.ainativecommerce.commerce.catalog.ImportReport;
import io.micrometer.observation.Observation;
import io.micrometer.observation.ObservationRegistry;
import java.util.Objects;
import java.util.Optional;
import org.jspecify.annotations.Nullable;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.boot.ApplicationArguments;
import org.springframework.boot.ApplicationRunner;
import org.springframework.context.annotation.Conditional;
import org.springframework.core.io.Resource;
import org.springframework.core.io.ResourceLoader;
import org.springframework.stereotype.Component;
import tools.jackson.databind.json.JsonMapper;

/**
 * Imports the file at {@code anc.catalog.import.location} at startup (the ABO seed in the {@code seed} profile).
 * The run is wrapped in a {@code catalog.import} observation, so it is traced and every outbox row it writes
 * carries a {@code trace_parent}. Any problem fails startup loudly; nothing is written for an invalid file. A
 * completed run is remembered, so the one-shot mode ({@link ExitAfterImport}) exits only after a real import.
 */
@Component
@Conditional(ImportLocationCondition.class)
class ImportFileLoader implements ApplicationRunner {

    static final String OBSERVATION_NAME = "catalog.import";

    private static final Logger log = LoggerFactory.getLogger(ImportFileLoader.class);

    private final CatalogImport catalogImport;
    private final CatalogImportFileReader reader;
    private final ResourceLoader resourceLoader;
    private final ObservationRegistry observations;
    private final String location;
    private volatile @Nullable ImportReport completed;

    ImportFileLoader(
            CatalogImport catalogImport,
            JsonMapper jsonMapper,
            ResourceLoader resourceLoader,
            ObjectProvider<ObservationRegistry> observations,
            CatalogProperties properties) {
        this.catalogImport = catalogImport;
        this.reader = new CatalogImportFileReader(jsonMapper);
        this.resourceLoader = resourceLoader;
        this.observations = observations.getIfAvailable(() -> ObservationRegistry.NOOP);
        this.location = Objects.requireNonNull(properties.importSettings().location(), "anc.catalog.import.location");
    }

    @Override
    public void run(ApplicationArguments args) {
        load();
    }

    /** The report of the last import that completed (its {@code catalog.import} observation has stopped). */
    Optional<ImportReport> completedImport() {
        return Optional.ofNullable(completed);
    }

    ImportReport load() {
        ImportReport report = Objects.requireNonNull(Observation.createNotStarted(OBSERVATION_NAME, observations)
                .contextualName("catalog import")
                .lowCardinalityKeyValue("catalog.import.format", "v1")
                .observe(() -> {
                    Resource resource = resourceLoader.getResource(location);
                    log.atInfo().addKeyValue("location", location).log("Importing catalog file {}", location);
                    CatalogImportBatch batch = reader.read(resource);
                    return catalogImport.importCatalog(batch);
                }));
        completed = report;
        return report;
    }
}
