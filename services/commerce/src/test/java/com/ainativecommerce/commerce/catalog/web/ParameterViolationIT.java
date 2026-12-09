package com.ainativecommerce.commerce.catalog.web;

import static org.assertj.core.api.Assertions.assertThat;

import com.ainativecommerce.commerce.CommerceIntegrationTest;
import com.ainativecommerce.commerce.catalog.internal.ContractValidation;
import com.ainativecommerce.commerce.catalog.web.ContractClient.ContractResponse;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.stream.Collectors;
import java.util.stream.Stream;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.MethodSource;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.test.web.servlet.assertj.MockMvcTester;
import tools.jackson.databind.json.JsonMapper;

/**
 * ADR-0008 request-parameter drift check: every constrained query and path parameter of the contract has violating
 * values, and each one yields {@code 400} with the validation-error problem type and an {@code errors[]} entry naming
 * the parameter. {@link #everyContractConstraintHasAViolatingCase()} fails when the contract gains a parameter or a
 * constraint keyword without a case here, so server validation cannot silently lag behind the contract.
 */
@CommerceIntegrationTest
@AutoConfigureMockMvc
class ParameterViolationIT {

    private static final String VALIDATION_ERROR = "https://ai-native-commerce.example/problems/validation-error";
    private static final String VALID_UUID = "0193f0a1-4c2e-7b5d-9a10-3e5f7c9d1b2a";

    /**
     * A violating value for one parameter.
     *
     * @param keyword the contract schema keyword the value violates
     * @param value the value as it appears in the URI, percent-encoded ({@code %2B1} is {@code +1}, {@code 1%200} is
     *     {@code "1 0"}, {@code %2310} is {@code #10}); a raw {@code +} in a query means a space
     */
    record Violation(String operationId, String parameter, String in, String keyword, String value) {

        String uri() {
            return switch (operationId) {
                case "listProducts" -> "/api/v1/products?" + parameter + "=" + value;
                case "getProduct" -> "/api/v1/products/" + value;
                case "getProductBySlug" -> "/api/v1/products/by-slug/" + value;
                default -> throw new IllegalArgumentException("No request for " + operationId);
            };
        }

        @Override
        public String toString() {
            return operationId + " " + parameter + "=" + (value.length() > 20 ? value.substring(0, 20) + "..." : value)
                    + " (" + keyword + ")";
        }
    }

    /**
     * Constraints that a client cannot violate through a request that reaches the handler, with the reason. An empty
     * path segment ({@code minLength: 1}) never matches the route, so it is a 404 and not a parameter error.
     */
    private static final Map<String, String> UNREACHABLE =
            Map.of("getProductBySlug slug minLength", "an empty path segment does not match /by-slug/{slug}");

    static Stream<Violation> violations() {
        return Stream.of(
                        query("categoryId", "format", "not-a-uuid", "123", "1-2-3-4-5", ""),
                        query(
                                "minPrice",
                                "pattern",
                                "abc",
                                "-1",
                                "1e3",
                                "1.234",
                                "01",
                                "12345678901",
                                "",
                                "%2B1",
                                "%201",
                                "1%20",
                                "0x10",
                                "1%2C5"),
                        query("maxPrice", "pattern", "abc", "-1", "1e3", "1.234", "%2B1", "%201", "0x10"),
                        query("page", "minimum", "-1"),
                        query("page", "maximum", "10001"),
                        // NumberUtils.parseNumber (Spring's default) would accept hex, '#', '+' and inner spaces
                        query("page", "type", "1.5", "abc", "0x10", "%2310", "%2B1", "1%200", "%201", "1e1"),
                        query("page", "format", "2147483648", "99999999999"), // beyond int32
                        query("size", "minimum", "0"),
                        query("size", "maximum", "101", "500"),
                        query("size", "type", "2.5", "abc", "0x10", "%2310", "%2B1", "1%200", "%201", "1e1"),
                        query("size", "format", "2147483648", "99999999999"), // beyond int32
                        query("sort", "enum", "unknown", "PRICE_ASC", "price-asc"),
                        path("getProduct", "productId", "format", "123", "not-a-uuid", VALID_UUID + "0"),
                        path(
                                "getProductBySlug",
                                "slug",
                                "pattern",
                                "Bad_Slug",
                                "-leading",
                                "trailing-",
                                "double--hyphen",
                                "UPPER"),
                        path("getProductBySlug", "slug", "maxLength", "a".repeat(129)))
                .flatMap(s -> s);
    }

    @Autowired
    MockMvcTester mvc;

    @Autowired
    JsonMapper json;

    ContractClient api;

    @BeforeEach
    void client() {
        api = new ContractClient(mvc, json);
    }

    @ParameterizedTest(name = "{0}")
    @MethodSource("violations")
    void aViolatingValueIsAValidationErrorNamingTheParameter(Violation violation) {
        ContractResponse response = api.get(violation.operationId(), violation.uri());

        assertThat(response.status()).isEqualTo(400);
        assertThat(response.contentType()).isEqualTo("application/problem+json");
        assertThat(response.body().get("type").asString()).isEqualTo(VALIDATION_ERROR);
        assertThat(response.body().get("errors").values()).anySatisfy(error -> {
            assertThat(error.get("name").asString()).isEqualTo(violation.parameter());
            assertThat(error.get("in").asString()).isEqualTo(violation.in());
            assertThat(error.get("reason").asString()).isNotBlank();
        });
    }

    @Test
    void everyContractConstraintHasAViolatingCase() {
        Set<String> covered = violations()
                .map(v -> v.operationId() + " " + v.parameter() + " " + v.keyword())
                .collect(Collectors.toSet());
        Set<String> required = new HashSet<>();
        for (ContractValidation.Parameter p : ContractValidation.commerceApi().parameters()) {
            if (List.of("query", "path").contains(p.in())) {
                p.constraints().forEach(k -> required.add(p.operationId() + " " + p.name() + " " + k));
            }
        }
        required.removeAll(UNREACHABLE.keySet());

        assertThat(required).as("contract parameters and constraints").isNotEmpty();
        assertThat(covered)
                .as("violating cases for every constrained parameter")
                .containsAll(required);
        assertThat(required)
                .as("cases for parameters/constraints the contract does not have")
                .containsAll(covered);
    }

    private static Stream<Violation> query(String parameter, String keyword, String... values) {
        return Stream.of(values).map(v -> new Violation("listProducts", parameter, "query", keyword, v));
    }

    private static Stream<Violation> path(String operationId, String parameter, String keyword, String... values) {
        return Stream.of(values).map(v -> new Violation(operationId, parameter, "path", keyword, v));
    }
}
