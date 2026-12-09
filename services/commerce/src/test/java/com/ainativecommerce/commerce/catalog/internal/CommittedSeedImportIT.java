package com.ainativecommerce.commerce.catalog.internal;

import static org.assertj.core.api.Assertions.assertThat;
import static org.junit.jupiter.api.Assumptions.assumeTrue;

import com.ainativecommerce.commerce.CommerceIntegrationTest;
import com.ainativecommerce.commerce.catalog.CatalogEventsView;
import com.ainativecommerce.commerce.catalog.CatalogImport;
import com.ainativecommerce.commerce.catalog.CatalogImportBatch;
import com.ainativecommerce.commerce.catalog.CategoryImport;
import com.ainativecommerce.commerce.catalog.ImportReport;
import com.ainativecommerce.commerce.catalog.ProductImport;
import com.ainativecommerce.commerce.catalog.web.ContractClient;
import com.ainativecommerce.commerce.catalog.web.ContractClient.ContractResponse;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.UUID;
import java.util.function.Function;
import java.util.stream.Collectors;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.core.io.ResourceLoader;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.test.web.servlet.assertj.MockMvcTester;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/**
 * The committed ABO seed ({@code data/seed/catalog.v1.json}, ADR-0010) imports cleanly, matches its manifest and
 * serves the increment demo; importing it again is a no-op. The file comes from the system property
 * {@code anc.seed.file} (set by failsafe in {@code pom.xml}). Until the seed is committed (1.2 T4), the test is
 * skipped through an assumption.
 *
 * <p>The IT database is shared with the sample and fixture catalogs of other ITs, so every check is scoped to the
 * seed's own keys and SKUs: never "exactly 8 roots" or the outbox table total.
 */
@CommerceIntegrationTest
@AutoConfigureMockMvc
class CommittedSeedImportIT {

    static final String SEED_FILE_PROPERTY = "anc.seed.file";

    private static Path seedFile;

    @Autowired
    CatalogImport catalogImport;

    @Autowired
    ResourceLoader resourceLoader;

    @Autowired
    JsonMapper json;

    @Autowired
    JdbcClient jdbc;

    @Autowired
    MockMvcTester mvc;

    @BeforeAll
    static void seedIsCommitted() {
        seedFile = Path.of(System.getProperty(SEED_FILE_PROPERTY, "../../data/seed/catalog.v1.json"))
                .toAbsolutePath()
                .normalize();
        assumeTrue(
                Files.isRegularFile(seedFile),
                () -> "Skipped: the committed seed " + seedFile + " does not exist yet (it is committed in increment"
                        + " 1.2 T4; system property " + SEED_FILE_PROPERTY + ")");
    }

    @Test
    void theSeedImportsOnceMatchingItsManifestAndThenWritesNothing() throws IOException {
        // Built with Path.toUri(), so the location is a valid file: URI on Windows too (file:/C:/...).
        CatalogImportBatch seed = new CatalogImportFileReader(json)
                .read(resourceLoader.getResource(seedFile.toUri().toString()));
        JsonNode counts = json.readTree(Files.readAllBytes(seedFile.resolveSibling("manifest.json")))
                .get("counts");
        int categoryCount = counts.get("categories").asInt();
        int productCount = counts.get("products").asInt();
        List<String> skus = seed.products().stream().map(ProductImport::sku).toList();
        List<String> rootKeys = seed.categories().stream()
                .map(CategoryImport::key)
                .filter(key -> !key.contains("/"))
                .toList();
        Map<String, Integer> perRoot = counts.get("perRoot").properties().stream()
                .collect(Collectors.toMap(Map.Entry::getKey, e -> e.getValue().asInt()));
        assertThat(perRoot)
                .as("manifest counts.perRoot covers the seed's roots")
                .containsOnlyKeys(rootKeys);
        assertThat(seed.categories()).hasSize(categoryCount);
        assertThat(seed.products()).hasSize(productCount);

        ImportReport first = catalogImport.importCatalog(seed);

        assertThat(first).isEqualTo(new ImportReport(categoryCount, 0, 0, productCount, 0, 0));
        assertThat(eventsPerSeedSku(skus))
                .as("exactly one outbox row per seed SKU")
                .hasSize(skus.size())
                .allSatisfy((sku, rows) -> assertThat(rows).as(sku).isEqualTo(1L));

        ContractClient api = new ContractClient(mvc, json);
        assertTheTreeHoldsTheSeedRoots(api, perRoot);
        assertTheFirstProductResolvesByItsTurkishSlug(api, seed.products().getFirst());

        ImportReport second = catalogImport.importCatalog(seed);

        assertThat(second).isEqualTo(new ImportReport(0, 0, categoryCount, 0, 0, productCount));
        assertThat(eventsPerSeedSku(skus))
                .as("the second import added no outbox rows")
                .hasSize(skus.size())
                .allSatisfy((sku, rows) -> assertThat(rows).as(sku).isEqualTo(1L));
    }

    /**
     * The seed's roots are a subset of the tree's roots (other ITs add their own), each with the manifest's product
     * count (every seed product is ACTIVE, and no other catalog uses the seed's categories).
     */
    private void assertTheTreeHoldsTheSeedRoots(ContractClient api, Map<String, Integer> perRoot) {
        CatalogEventsView view = new CatalogEventsView(jdbc, json);
        Map<String, JsonNode> treeRoots =
                api.get("getCategoryTree", "/api/v1/categories").body().get("categories").values().stream()
                        .collect(Collectors.toMap(node -> node.get("id").asString(), Function.identity()));
        for (String key : perRoot.keySet()) {
            UUID id = Objects.requireNonNull(view.categoryId(key), key);
            assertThat(treeRoots).as("seed root %s is a root of the tree", key).containsKey(id.toString());
            assertThat(treeRoots.get(id.toString()).get("productCount").asInt())
                    .as("products under seed root %s", key)
                    .isEqualTo(perRoot.get(key));
        }
    }

    private void assertTheFirstProductResolvesByItsTurkishSlug(ContractClient api, ProductImport product) {
        String trSlug = Slugger.productSlug(product.name().tr(), product.sku());

        ContractResponse detail = api.get("getProductBySlug", "/api/v1/products/by-slug/" + trSlug);

        assertThat(detail.status()).isEqualTo(200);
        assertThat(detail.body().get("sku").asString()).isEqualTo(product.sku());
        assertThat(detail.body().get("slug").get("tr").asString()).isEqualTo(trSlug);
    }

    /** Outbox rows per seed SKU, read through the consumer view {@code commerce.catalog_events_v1}. */
    private Map<String, Long> eventsPerSeedSku(List<String> skus) {
        return jdbc
                .sql("""
                        SELECT payload ->> 'sku' AS sku, count(*) AS n
                        FROM commerce.catalog_events_v1
                        WHERE payload ->> 'sku' IN (:skus)
                        GROUP BY payload ->> 'sku'""")
                .param("skus", skus)
                .query((rs, n) -> Map.entry(rs.getString("sku"), rs.getLong("n")))
                .list()
                .stream()
                .collect(Collectors.toMap(Map.Entry::getKey, Map.Entry::getValue));
    }
}
