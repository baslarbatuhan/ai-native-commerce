package com.ainativecommerce.commerce.catalog.web;

import static org.assertj.core.api.Assertions.assertThat;

import com.ainativecommerce.commerce.CommerceIntegrationTest;
import com.ainativecommerce.commerce.catalog.CatalogImport;
import com.ainativecommerce.commerce.catalog.web.ContractClient.ContractResponse;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.List;
import java.util.UUID;
import java.util.stream.StreamSupport;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.TestInstance;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.test.web.servlet.assertj.MockMvcTester;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/**
 * Every catalog read operation against Postgres, for 200 and each documented 4xx. Each response is validated against
 * {@code contracts/commerce.yaml} by {@link ContractClient}; the assertions here check the behaviour behind it.
 */
@CommerceIntegrationTest
@AutoConfigureMockMvc
@TestInstance(TestInstance.Lifecycle.PER_CLASS)
class CatalogApiIT {

    private static final String VALIDATION_ERROR = "https://ai-native-commerce.example/problems/validation-error";
    private static final String NOT_FOUND = "https://ai-native-commerce.example/problems/not-found";

    @Autowired
    MockMvcTester mvc;

    @Autowired
    JsonMapper json;

    @Autowired
    CatalogImport catalogImport;

    @Autowired
    JdbcClient jdbc;

    ContractClient api;
    CatalogFixture f;

    @BeforeAll
    void importFixture() {
        api = new ContractClient(mvc, json);
        f = new CatalogFixture().importInto(catalogImport, jdbc);
    }

    // --- listProducts ------------------------------------------------------------------------------------------

    @Test
    void listsActiveProductsOfACategoryAndItsDescendantsNewestFirst() {
        ContractResponse response = api.get("listProducts", "/api/v1/products?categoryId=" + f.root);

        assertThat(response.status()).isEqualTo(200);
        assertThat(ids(response)).containsExactly(f.d, f.c, f.b, f.a); // E is INACTIVE
        assertThat(response.body().get("page").toString())
                .isEqualTo("{\"number\":0,\"size\":24,\"totalElements\":4,\"totalPages\":1}");
    }

    @Test
    void categoryFilterIncludesDescendantsOnly() {
        assertThat(ids(api.get("listProducts", "/api/v1/products?categoryId=" + f.c1)))
                .containsExactlyInAnyOrder(f.a, f.b);
        assertThat(ids(api.get("listProducts", "/api/v1/products?categoryId=" + f.g)))
                .containsExactly(f.a);
        assertThat(ids(api.get("listProducts", "/api/v1/products?categoryId=" + f.c2)))
                .containsExactly(f.c);
    }

    @Test
    void summaryCarriesTheContractMembersAndOmitsAbsentOnes() {
        JsonNode content = api.get("listProducts", "/api/v1/products?categoryId=" + f.root)
                .body()
                .get("content");
        JsonNode a = product(content, f.a);
        JsonNode b = product(content, f.b);

        assertThat(a.get("sku").asString()).isEqualTo(f.skuA);
        assertThat(a.get("brand").asString()).isEqualTo("Kuzina");
        assertThat(a.get("price").toString()).isEqualTo("{\"amount\":\"100.00\",\"currency\":\"TRY\"}");
        assertThat(a.get("inStock").asBoolean()).isTrue();
        assertThat(a.get("primaryImage").toString())
                .isEqualTo("{\"url\":\"https://example.com/images/a.jpg\",\"width\":256,\"height\":256}");
        assertThat(a.get("category").get("id").asString()).isEqualTo(f.g.toString());
        assertThat(a.get("slug").get("tr").asString()).endsWith("-" + f.skuA.toLowerCase(java.util.Locale.ROOT));
        assertThat(a.has("description")).as("summary has no detail members").isFalse();

        assertThat(b.get("inStock").asBoolean()).isFalse();
        assertThat(b.has("brand")).isFalse();
        assertThat(b.has("primaryImage")).isFalse();
    }

    @Test
    void priceBoundsAreInclusive() {
        String base = "/api/v1/products?categoryId=" + f.root;

        assertThat(ids(api.get("listProducts", base + "&minPrice=250.5&maxPrice=999.99")))
                .containsExactlyInAnyOrder(f.b, f.c, f.d);
        assertThat(ids(api.get("listProducts", base + "&minPrice=250.50&maxPrice=250.5")))
                .containsExactlyInAnyOrder(f.b, f.c);
        assertThat(ids(api.get("listProducts", base + "&maxPrice=100"))).containsExactly(f.a);
        assertThat(ids(api.get("listProducts", base + "&minPrice=1000"))).isEmpty();
    }

    @Test
    void priceSortsBreakTiesById() {
        String base = "/api/v1/products?categoryId=" + f.root;
        List<UUID> tied = byPostgresUuidOrder(List.of(f.b, f.c)); // equal price 250.50

        assertThat(ids(api.get("listProducts", base + "&sort=price_asc")))
                .containsExactly(f.a, tied.get(0), tied.get(1), f.d);
        assertThat(ids(api.get("listProducts", base + "&sort=price_desc")))
                .containsExactly(f.d, tied.get(1), tied.get(0), f.a);
    }

    @Test
    void pagesAreStableAndAPageBeyondTheEndIsEmpty() {
        String base = "/api/v1/products?categoryId=" + f.root + "&sort=price_asc&size=3";

        ContractResponse first = api.get("listProducts", base + "&page=0");
        ContractResponse second = api.get("listProducts", base + "&page=1");
        ContractResponse beyond = api.get("listProducts", base + "&page=7");

        List<UUID> all = new ArrayList<>(ids(first));
        all.addAll(ids(second));
        assertThat(all).doesNotHaveDuplicates().hasSize(4);
        assertThat(second.body().get("page").toString())
                .isEqualTo("{\"number\":1,\"size\":3,\"totalElements\":4,\"totalPages\":2}");
        assertThat(beyond.status()).isEqualTo(200);
        assertThat(beyond.body().get("content").isEmpty()).isTrue();
        assertThat(beyond.body().get("page").toString())
                .isEqualTo("{\"number\":7,\"size\":3,\"totalElements\":4,\"totalPages\":2}");
    }

    @Test
    void anUnknownCategoryYieldsAnEmptyPage() {
        ContractResponse response = api.get("listProducts", "/api/v1/products?categoryId=" + UUID.randomUUID());

        assertThat(response.status()).isEqualTo(200);
        assertThat(response.body().get("content").isEmpty()).isTrue();
        assertThat(response.body().get("page").toString())
                .isEqualTo("{\"number\":0,\"size\":24,\"totalElements\":0,\"totalPages\":0}");
    }

    @Test
    void listsWithoutFiltersAndWithTheMaximumPageSize() {
        ContractResponse response = api.get("listProducts", "/api/v1/products?size=100&page=0");

        assertThat(response.status()).isEqualTo(200);
        assertThat(response.body().get("page").get("size").asInt()).isEqualTo(100);
        assertThat(response.body().get("page").get("totalElements").asLong()).isGreaterThanOrEqualTo(4);
    }

    @Test
    void minPriceAboveMaxPriceIsAValidationError() {
        ContractResponse response = api.get("listProducts", "/api/v1/products?minPrice=500&maxPrice=499.99");

        assertThat(response.status()).isEqualTo(400);
        assertThat(response.body().get("type").asString()).isEqualTo(VALIDATION_ERROR);
        assertThat(response.body().get("instance").asString()).isEqualTo("/api/v1/products");
        assertThat(response.body().get("errors").toString())
                .isEqualTo(
                        "[{\"name\":\"minPrice\",\"in\":\"query\",\"reason\":\"must not be greater than maxPrice\"}]");
        assertThat(response.body().get("traceId").asString()).matches("[0-9a-f]{32}");
    }

    @Test
    void severalInvalidParametersAreReportedTogether() {
        ContractResponse response = api.get("listProducts", "/api/v1/products?size=500&page=-1&minPrice=abc");

        assertThat(response.status()).isEqualTo(400);
        assertThat(response.body().get("detail").asString()).isEqualTo("3 request parameters are invalid.");
        assertThat(response.body().get("errors").values())
                .extracting(e -> e.get("name").asString())
                .containsExactlyInAnyOrder("size", "page", "minPrice");
    }

    /** Spring's default number parsing would read these as size 100, page 16 and size 10 (QA review S1). */
    @Test
    void integerParametersAcceptPlainDecimalsOnly() {
        for (String query : List.of("size=0x64", "page=%2310", "size=1%200", "page=99999999999")) {
            ContractResponse response = api.get("listProducts", "/api/v1/products?" + query);

            assertThat(response.status()).as(query).isEqualTo(400);
            assertThat(response.body().get("errors").get(0).get("reason").asString())
                    .as(query)
                    .isEqualTo("must be an integer");
        }
    }

    /** The contract's reasons are English whatever the client's or the JVM's locale (the dev machine is Turkish). */
    @Test
    void validationReasonsAreEnglishForATurkishClient() {
        String longSlug = "a".repeat(129);
        var list = mvc.get()
                .uri("/api/v1/products?size=500&page=-1")
                .header("Accept-Language", "tr-TR")
                .exchange();
        var slug = mvc.get()
                .uri("/api/v1/products/by-slug/" + longSlug)
                .header("Accept-Language", "tr-TR")
                .exchange();

        assertThat(json.readTree(list.getResponse().getContentAsByteArray())
                        .get("errors")
                        .values())
                .extracting(
                        e -> e.get("name").asString() + ": " + e.get("reason").asString())
                .containsExactlyInAnyOrder(
                        "size: must be less than or equal to 100", "page: must be greater than or equal to 0");
        assertThat(json.readTree(slug.getResponse().getContentAsByteArray())
                        .get("errors")
                        .values())
                .extracting(e -> e.get("reason").asString())
                .containsExactly("must be at most 128 characters long");
    }

    // --- getProduct --------------------------------------------------------------------------------------------

    @Test
    void getsTheFullDetailOfAProduct() {
        ContractResponse response = api.get("getProduct", "/api/v1/products/" + f.a);

        assertThat(response.status()).isEqualTo(200);
        JsonNode a = response.body();
        assertThat(a.get("id").asString()).isEqualTo(f.a.toString());
        assertThat(a.get("stockQuantity").asInt()).isEqualTo(42);
        assertThat(a.get("description").get("tr").asString()).isEqualTo("Alüminyum tava.");
        assertThat(a.get("highlights").get("en").values()).hasSize(2);
        assertThat(a.get("attributes").propertyNames()).containsExactly("color", "material");
        assertThat(a.get("images").values()).hasSize(2);
        assertThat(a.get("images").get(1).has("width")).isFalse();
        assertThat(a.get("categoryPath").values())
                .extracting(c -> c.get("id").asString())
                .containsExactly(f.root.toString(), f.c1.toString(), f.g.toString());
        assertThat(a.get("createdAt").asString()).endsWith("Z");
    }

    @Test
    void aMinimalProductHasEmptyCollectionsAndNoDescription() {
        JsonNode b = api.get("getProduct", "/api/v1/products/" + f.b).body();

        assertThat(b.has("description")).isFalse();
        assertThat(b.has("brand")).isFalse();
        assertThat(b.has("primaryImage")).isFalse();
        assertThat(b.get("highlights").toString()).isEqualTo("{\"en\":[],\"tr\":[]}");
        assertThat(b.get("attributes").toString()).isEqualTo("{}");
        assertThat(b.get("images").toString()).isEqualTo("[]");
        assertThat(b.get("stockQuantity").asInt()).isZero();
        assertThat(b.get("inStock").asBoolean()).isFalse();
    }

    @Test
    void anInactiveOrUnknownProductIsNotFound() {
        for (UUID id : List.of(f.e, UUID.randomUUID())) {
            ContractResponse response = api.get("getProduct", "/api/v1/products/" + id);

            assertThat(response.status()).isEqualTo(404);
            assertThat(response.body().get("type").asString()).isEqualTo(NOT_FOUND);
            assertThat(response.body().get("title").asString()).isEqualTo("Resource not found");
            assertThat(response.body().get("detail").asString()).isEqualTo("No active product with id " + id + ".");
            assertThat(response.body().get("instance").asString()).isEqualTo("/api/v1/products/" + id);
            assertThat(response.body().get("traceId").asString()).matches("[0-9a-f]{32}");
        }
    }

    @Test
    void aMalformedProductIdIsAValidationError() {
        ContractResponse response = api.get("getProduct", "/api/v1/products/not-a-uuid");

        assertThat(response.status()).isEqualTo(400);
        assertThat(response.body().get("errors").toString())
                .isEqualTo("[{\"name\":\"productId\",\"in\":\"path\",\"reason\":\"must be a UUID\"}]");
    }

    // --- getProductBySlug --------------------------------------------------------------------------------------

    @Test
    void findsAProductBySlugInEitherLocale() {
        String en = f.slugEn(jdbc, f.a);
        String tr = f.slugTr(jdbc, f.a);
        assertThat(en).isNotEqualTo(tr);

        ContractResponse byEn = api.get("getProductBySlug", "/api/v1/products/by-slug/" + en);
        ContractResponse byTr = api.get("getProductBySlug", "/api/v1/products/by-slug/" + tr);

        assertThat(byEn.status()).isEqualTo(200);
        assertThat(byTr.status()).isEqualTo(200);
        assertThat(byEn.body()).isEqualTo(byTr.body());
        assertThat(byTr.body().get("slug").get("tr").asString()).isEqualTo(tr);
        assertThat(byEn.body().get("slug").get("en").asString()).isEqualTo(en);
    }

    @Test
    void anInactiveOrUnknownSlugIsNotFound() {
        for (String slug : List.of(f.slugEn(jdbc, f.e), "no-such-product-" + f.token)) {
            ContractResponse response = api.get("getProductBySlug", "/api/v1/products/by-slug/" + slug);

            assertThat(response.status()).isEqualTo(404);
            assertThat(response.body().get("type").asString()).isEqualTo(NOT_FOUND);
            assertThat(response.body().get("detail").asString()).isEqualTo("No active product with slug " + slug + ".");
        }
    }

    @Test
    void aMalformedSlugIsAValidationError() {
        ContractResponse response = api.get("getProductBySlug", "/api/v1/products/by-slug/Bad_Slug");

        assertThat(response.status()).isEqualTo(400);
        assertThat(response.body().get("type").asString()).isEqualTo(VALIDATION_ERROR);
        assertThat(response.body().get("errors").get(0).get("name").asString()).isEqualTo("slug");
        assertThat(response.body().get("errors").get(0).get("in").asString()).isEqualTo("path");
    }

    // --- getCategoryTree ---------------------------------------------------------------------------------------

    @Test
    void theCategoryTreeCountsActiveProductsInEachSubtree() {
        ContractResponse response = api.get("getCategoryTree", "/api/v1/categories");

        assertThat(response.status()).isEqualTo(200);
        JsonNode root = StreamSupport.stream(response.body().get("categories").spliterator(), false)
                .filter(n -> n.get("id").asString().equals(f.root.toString()))
                .findFirst()
                .orElseThrow();
        assertThat(root.get("productCount").asInt()).isEqualTo(4); // A, B, C, D; E is INACTIVE
        assertThat(root.get("children").values())
                .extracting(
                        n -> n.get("id").asString(), n -> n.get("productCount").asInt())
                .containsExactly(
                        org.assertj.core.groups.Tuple.tuple(f.c1.toString(), 2),
                        org.assertj.core.groups.Tuple.tuple(f.c2.toString(), 1));
        JsonNode g = root.get("children").get(0).get("children").get(0);
        assertThat(g.get("id").asString()).isEqualTo(f.g.toString());
        assertThat(g.get("productCount").asInt()).isEqualTo(1);
        assertThat(g.get("children").isEmpty()).isTrue();
        assertThat(root.get("slug").get("en").asString()).startsWith("cat-" + f.token);
    }

    // --- unknown paths -----------------------------------------------------------------------------------------

    @Test
    void anUnknownPathIsANotFoundProblem() {
        var result = mvc.get().uri("/api/v1/nothing-here").exchange();

        assertThat(result).hasStatus(404);
        assertThat(result.getResponse().getContentType()).isEqualTo("application/problem+json");
        JsonNode body = json.readTree(result.getResponse().getContentAsByteArray());
        assertThat(body.get("type").asString()).isEqualTo(NOT_FOUND);
        assertThat(body.get("instance").asString()).isEqualTo("/api/v1/nothing-here");
    }

    private static List<UUID> ids(ContractResponse response) {
        return response.body().get("content").values().stream()
                .map(n -> UUID.fromString(n.get("id").asString()))
                .toList();
    }

    private static JsonNode product(JsonNode content, UUID id) {
        return content.values().stream()
                .filter(n -> n.get("id").asString().equals(id.toString()))
                .findFirst()
                .orElseThrow();
    }

    /** Postgres compares uuids bytewise (unsigned), which is the order of their lowercase canonical strings. */
    static List<UUID> byPostgresUuidOrder(List<UUID> ids) {
        return ids.stream().sorted(Comparator.comparing(UUID::toString)).toList();
    }
}
