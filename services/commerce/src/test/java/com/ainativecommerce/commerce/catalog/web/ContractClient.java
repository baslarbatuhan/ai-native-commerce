package com.ainativecommerce.commerce.catalog.web;

import static org.assertj.core.api.Assertions.assertThat;

import com.ainativecommerce.commerce.catalog.internal.ContractValidation;
import java.net.URI;
import java.util.Objects;
import org.springframework.mock.web.MockHttpServletResponse;
import org.springframework.test.web.servlet.assertj.MockMvcTester;
import org.springframework.test.web.servlet.assertj.MvcTestResult;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/**
 * Calls the API through {@link MockMvcTester} and validates every response against {@code contracts/commerce.yaml}:
 * the status must be documented for the operation, and the media type and body must match its schema (ADR-0008).
 */
public final class ContractClient {

    /** A response that already passed contract validation. */
    public record ContractResponse(int status, String contentType, JsonNode body) {}

    private final MockMvcTester mvc;
    private final JsonMapper json;
    private final ContractValidation contract = ContractValidation.commerceApi();

    public ContractClient(MockMvcTester mvc, JsonMapper json) {
        this.mvc = mvc;
        this.json = json;
    }

    /**
     * {@code GET uri} as the operation {@code operationId}.
     *
     * @param uri path and query, already percent-encoded and sent as is (e.g. {@code /api/v1/products?size=1%200}
     *     sends {@code size="1 0"}); it is not a URI template
     */
    public ContractResponse get(String operationId, String uri) {
        MvcTestResult result = mvc.get().uri(URI.create(uri)).exchange();
        MockHttpServletResponse response = result.getResponse();
        String contentType = Objects.requireNonNullElse(response.getContentType(), "");
        JsonNode body = json.readTree(response.getContentAsByteArray());
        assertThat(contract.validate(operationId, response.getStatus(), contentType, body))
                .as("GET %s -> %d %s %s violates the contract", uri, response.getStatus(), contentType, body)
                .isEmpty();
        return new ContractResponse(response.getStatus(), contentType, body);
    }
}
