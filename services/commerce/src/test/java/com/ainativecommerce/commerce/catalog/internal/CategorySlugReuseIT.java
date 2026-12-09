package com.ainativecommerce.commerce.catalog.internal;

import static com.ainativecommerce.commerce.catalog.internal.TestProducts.category;
import static com.ainativecommerce.commerce.catalog.internal.TestProducts.token;
import static org.assertj.core.api.Assertions.assertThat;

import com.ainativecommerce.commerce.CommerceIntegrationTest;
import com.ainativecommerce.commerce.catalog.CatalogImport;
import com.ainativecommerce.commerce.catalog.CatalogImportBatch;
import com.ainativecommerce.commerce.catalog.CategoryImport;
import com.ainativecommerce.commerce.catalog.ImportReport;
import com.ainativecommerce.commerce.shared.LocalizedText;
import java.util.List;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.jdbc.core.simple.JdbcClient;

/**
 * Slugs that move between categories within one import. Postgres checks the (non-deferrable) slug UNIQUE
 * constraints per statement and Hibernate flushes inserts before updates, so the importer must free the old slugs
 * first.
 */
@CommerceIntegrationTest
class CategorySlugReuseIT {

    @Autowired
    CatalogImport catalogImport;

    @Autowired
    JdbcClient jdbc;

    String t;

    @BeforeEach
    void setUp() {
        t = token();
    }

    private ImportReport importCategories(CategoryImport... categories) {
        return catalogImport.importCatalog(new CatalogImportBatch(List.of(categories), List.of()));
    }

    private LocalizedText slugs(String key) {
        return jdbc.sql("SELECT slug_en, slug_tr FROM commerce.category WHERE key = :key")
                .param("key", key)
                .query((rs, n) -> LocalizedText.of(rs.getString(1), rs.getString(2)))
                .single();
    }

    @Test
    void aRenamedCategorysOldSlugCanBeTakenByANewCategoryInTheSameImport() {
        importCategories(category(t + "-a", "Foo " + t, "Fu " + t));

        ImportReport report = importCategories(
                category(t + "-a", "Bar " + t, "Bar Tr " + t), category(t + "-b", "Foo " + t, "Fu " + t));

        assertThat(report).isEqualTo(new ImportReport(1, 1, 0, 0, 0, 0));
        assertThat(slugs(t + "-a")).isEqualTo(LocalizedText.of("bar-" + t, "bar-tr-" + t));
        assertThat(slugs(t + "-b")).isEqualTo(LocalizedText.of("foo-" + t, "fu-" + t));
    }

    @Test
    void twoCategoriesCanSwapTheirNames() {
        importCategories(category(t + "-a", "Foo " + t, "Fu " + t), category(t + "-b", "Bar " + t, "Bar Tr " + t));

        ImportReport report = importCategories(
                category(t + "-a", "Bar " + t, "Bar Tr " + t), category(t + "-b", "Foo " + t, "Fu " + t));

        assertThat(report).isEqualTo(new ImportReport(0, 2, 0, 0, 0, 0));
        assertThat(slugs(t + "-a")).isEqualTo(LocalizedText.of("bar-" + t, "bar-tr-" + t));
        assertThat(slugs(t + "-b")).isEqualTo(LocalizedText.of("foo-" + t, "fu-" + t));
    }

    @Test
    void aSlugCanMoveBetweenLocalesOfTheSameCategory() {
        importCategories(category(t + "-a", "Foo " + t, "Bar " + t));

        importCategories(category(t + "-a", "Bar " + t, "Foo " + t));

        assertThat(slugs(t + "-a")).isEqualTo(LocalizedText.of("bar-" + t, "foo-" + t));
    }
}
