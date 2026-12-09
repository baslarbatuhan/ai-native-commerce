package com.ainativecommerce.commerce.catalog.web;

import static org.assertj.core.api.Assertions.assertThat;

import com.ainativecommerce.commerce.CommerceIntegrationTest;
import com.ainativecommerce.commerce.catalog.web.ContractClient.ContractResponse;
import java.math.BigDecimal;
import java.util.List;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.test.web.servlet.assertj.MockMvcTester;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/**
 * The 1.1 sample catalog (a test fixture since 1.2; the dev catalog is the ABO seed) imports through the startup
 * loader and serves the 1.1 increment
 * demo: two roots with two leaves each, a filtered and sorted product list, and a product by its Turkish slug.
 */
@CommerceIntegrationTest(properties = "anc.catalog.import.location=classpath:catalog/sample-catalog.json")
@AutoConfigureMockMvc
class SampleCatalogIT {

    @Autowired
    MockMvcTester mvc;

    @Autowired
    JsonMapper json;

    ContractClient api;

    @BeforeEach
    void client() {
        api = new ContractClient(mvc, json);
    }

    @Test
    void theCategoryTreeHasTwoRootsWithTwoLeavesEach() {
        JsonNode homeKitchen = root("home-kitchen");
        JsonNode fashion = root("fashion");

        assertThat(homeKitchen.get("slug").get("tr").asString()).isEqualTo("ev-ve-mutfak");
        assertThat(homeKitchen.get("children").values())
                .extracting(
                        n -> n.get("slug").get("en").asString(),
                        n -> n.get("productCount").asInt())
                .containsExactly(
                        org.assertj.core.groups.Tuple.tuple("kitchen-accessories", 9),
                        org.assertj.core.groups.Tuple.tuple("home-decoration", 5));
        assertThat(homeKitchen.get("productCount").asInt()).isEqualTo(14);
        assertThat(fashion.get("children").values())
                .extracting(
                        n -> n.get("slug").get("tr").asString(),
                        n -> n.get("productCount").asInt())
                .containsExactly(
                        org.assertj.core.groups.Tuple.tuple("erkek-ayakkabilari", 4), // one of 5 is INACTIVE
                        org.assertj.core.groups.Tuple.tuple("kadin-cantalari", 5));
    }

    @Test
    void theDemoQueriesWork() {
        String homeKitchen = root("home-kitchen").get("id").asString();

        ContractResponse page = api.get(
                "listProducts", "/api/v1/products?categoryId=" + homeKitchen + "&minPrice=500&sort=price_asc&size=5");
        List<BigDecimal> prices = page.body().get("content").values().stream()
                .map(p -> new BigDecimal(p.get("price").get("amount").asString()))
                .toList();
        assertThat(prices)
                .hasSize(5)
                .isSorted()
                .allSatisfy(p -> assertThat(p).isGreaterThanOrEqualTo(new BigDecimal("500")));
        assertThat(page.body().get("page").get("totalElements").asLong()).isEqualTo(9); // both leaves
        JsonNode cheapest = page.body().get("content").get(0);
        assertThat(cheapest.get("name").get("tr").asString()).isEqualTo("Kesme Tahtası");

        String trSlug = cheapest.get("slug").get("tr").asString();
        assertThat(trSlug).isEqualTo("kesme-tahtasi-kitbrdcho053");
        ContractResponse detail = api.get("getProductBySlug", "/api/v1/products/by-slug/" + trSlug);
        assertThat(detail.status()).isEqualTo(200);
        assertThat(detail.body().get("slug").get("en").asString()).isEqualTo("chopping-board-kitbrdcho053");
        assertThat(detail.body().get("categoryPath").values())
                .extracting(c -> c.get("slug").get("en").asString())
                .containsExactly("home-kitchen", "kitchen-accessories");
    }

    private JsonNode root(String enSlug) {
        return api.get("getCategoryTree", "/api/v1/categories").body().get("categories").values().stream()
                .filter(n -> n.get("slug").get("en").asString().equals(enSlug))
                .findFirst()
                .orElseThrow();
    }
}
