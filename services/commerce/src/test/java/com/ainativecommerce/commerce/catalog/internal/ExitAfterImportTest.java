package com.ainativecommerce.commerce.catalog.internal;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatIllegalStateException;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

import com.ainativecommerce.commerce.catalog.ImportReport;
import java.time.Duration;
import java.util.Currency;
import java.util.Optional;
import org.jspecify.annotations.Nullable;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.support.DefaultListableBeanFactory;
import org.springframework.boot.SpringApplication;
import org.springframework.boot.context.event.ApplicationReadyEvent;
import org.springframework.context.support.GenericApplicationContext;

/** The one-shot exit closes the context only when the flag is set and an import has completed. */
class ExitAfterImportTest {

    private static final String LOCATION = "classpath:catalog/test-catalog.json";

    private GenericApplicationContext context;

    @BeforeEach
    void startContext() {
        context = new GenericApplicationContext();
        context.refresh();
    }

    @AfterEach
    void closeContext() {
        context.close();
    }

    @Test
    void withoutTheFlagTheContextStaysActive() {
        listener(false, completedLoader()).onApplicationReady(ready());

        assertThat(context.isActive()).isTrue();
    }

    @Test
    void withTheFlagAndACompletedImportTheContextIsClosed() {
        listener(true, completedLoader()).onApplicationReady(ready());

        assertThat(context.isActive()).isFalse();
    }

    @Test
    void withTheFlagButNoLoaderStartupFailsInsteadOfExiting() {
        ExitAfterImport listener = listener(true, null);

        assertThatIllegalStateException()
                .isThrownBy(() -> listener.onApplicationReady(ready()))
                .withMessageContaining("no catalog import completed");
        assertThat(context.isActive()).isTrue();
    }

    @Test
    void withTheFlagButAnImportThatDidNotCompleteStartupFailsInsteadOfExiting() {
        ImportFileLoader loader = mock(ImportFileLoader.class);
        when(loader.completedImport()).thenReturn(Optional.empty());
        ExitAfterImport listener = listener(true, loader);

        assertThatIllegalStateException()
                .isThrownBy(() -> listener.onApplicationReady(ready()))
                .withMessageContaining("no catalog import completed");
        assertThat(context.isActive()).isTrue();
    }

    private static ImportFileLoader completedLoader() {
        ImportFileLoader loader = mock(ImportFileLoader.class);
        when(loader.completedImport()).thenReturn(Optional.of(new ImportReport(3, 0, 0, 3, 0, 0)));
        return loader;
    }

    private static ExitAfterImport listener(boolean exitAfterImport, @Nullable ImportFileLoader loader) {
        DefaultListableBeanFactory beans = new DefaultListableBeanFactory();
        if (loader != null) {
            beans.registerSingleton("importFileLoader", loader);
        }
        CatalogProperties properties = new CatalogProperties(
                Currency.getInstance("TRY"), new CatalogProperties.Import(LOCATION, exitAfterImport));
        return new ExitAfterImport(properties, beans.getBeanProvider(ImportFileLoader.class));
    }

    private ApplicationReadyEvent ready() {
        return new ApplicationReadyEvent(new SpringApplication(), new String[0], context, Duration.ZERO);
    }
}
