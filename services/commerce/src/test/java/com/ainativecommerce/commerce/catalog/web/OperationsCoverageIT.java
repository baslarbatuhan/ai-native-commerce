package com.ainativecommerce.commerce.catalog.web;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.fail;

import com.ainativecommerce.commerce.CommerceIntegrationTest;
import com.ainativecommerce.commerce.catalog.CatalogImport;
import com.ainativecommerce.commerce.catalog.internal.ContractValidation;
import com.ainativecommerce.commerce.catalog.internal.ContractValidation.DocumentedResponse;
import com.ainativecommerce.commerce.catalog.web.ContractClient.ContractResponse;
import java.util.Map;
import java.util.UUID;
import java.util.function.Function;
import java.util.stream.Stream;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.TestInstance;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.MethodSource;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.test.web.servlet.assertj.MockMvcTester;
import tools.jackson.databind.json.JsonMapper;

/**
 * Operations coverage (ADR-0008): the cases are derived from the contract, one per operation and documented status
 * below 500, so an operation or status added to {@code contracts/commerce.yaml} without a request here fails. Each
 * case sends its request and validates the response against the contract. The 500 responses are covered by
 * {@code ProblemDetailsAdviceTest}, since a healthy server cannot be made to fail through the API.
 */
@CommerceIntegrationTest
@AutoConfigureMockMvc
@TestInstance(TestInstance.Lifecycle.PER_CLASS)
class OperationsCoverageIT {

    /** A request that makes the operation answer with the status, keyed by {@code "<operationId> <status>"}. */
    private final Map<String, Function<CatalogFixture, String>> requests = Map.of(
            "listProducts 200", fx -> "/api/v1/products?categoryId=" + fx.root + "&sort=price_asc&size=2",
            "listProducts 400", fx -> "/api/v1/products?size=500",
            "getProduct 200", fx -> "/api/v1/products/" + fx.a,
            "getProduct 400", fx -> "/api/v1/products/123",
            "getProduct 404", fx -> "/api/v1/products/" + UUID.randomUUID(),
            "getProductBySlug 200", fx -> "/api/v1/products/by-slug/" + fx.slugTr(this.jdbc, fx.a),
            "getProductBySlug 400", fx -> "/api/v1/products/by-slug/double--hyphen",
            "getProductBySlug 404", fx -> "/api/v1/products/by-slug/unknown-" + fx.token,
            "getCategoryTree 200", fx -> "/api/v1/categories");

    @Autowired
    MockMvcTester mvc;

    @Autowired
    JsonMapper json;

    @Autowired
    CatalogImport catalogImport;

    @Autowired
    JdbcClient jdbc;

    ContractClient api;
    CatalogFixture fixture;

    @BeforeAll
    void importFixture() {
        api = new ContractClient(mvc, json);
        fixture = new CatalogFixture().importInto(catalogImport, jdbc);
    }

    static Stream<DocumentedResponse> documentedResponses() {
        return ContractValidation.commerceApi().responses().stream().filter(r -> r.status() < 500);
    }

    @ParameterizedTest(name = "{0}")
    @MethodSource("documentedResponses")
    void everyDocumentedResponseIsProducedAndMatchesTheContract(DocumentedResponse documented) {
        Function<CatalogFixture, String> request = requests.get(documented.operationId() + " " + documented.status());
        if (request == null) {
            fail(
                    "No validated request for %s %d: add one to %s",
                    documented.operationId(), documented.status(), OperationsCoverageIT.class.getSimpleName());
        }

        ContractResponse response = api.get(documented.operationId(), request.apply(fixture));

        assertThat(response.status()).isEqualTo(documented.status());
        assertThat(response.contentType()).startsWith(documented.mediaType());
    }

    @Test
    void everyOperationOfTheContractIsCoveredAndNothingElse() {
        assertThat(documentedResponses().map(r -> r.operationId() + " " + r.status()))
                .as("documented responses below 500 vs requests in this test")
                .containsExactlyInAnyOrderElementsOf(requests.keySet());
        assertThat(requests.keySet().stream()
                        .map(k -> k.substring(0, k.indexOf(' ')))
                        .distinct())
                .containsExactlyInAnyOrderElementsOf(
                        ContractValidation.commerceApi().operationIds());
    }
}
