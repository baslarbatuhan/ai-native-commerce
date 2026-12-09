package com.ainativecommerce.commerce.catalog.internal;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import com.ainativecommerce.commerce.catalog.internal.ContractValidation.DocumentedResponse;
import com.ainativecommerce.commerce.catalog.internal.ContractValidation.Parameter;
import java.util.Set;
import org.junit.jupiter.api.Test;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.node.ObjectNode;

/** The contract helper itself: it resolves the contract's schemas and rejects what the contract forbids. */
class ContractValidationTest {

    private final ContractValidation contract = ContractValidation.commerceApi();

    @Test
    void enumeratesTheOperationsAndTheirDocumentedResponses() {
        assertThat(contract.operationIds())
                .containsExactly("listProducts", "getProduct", "getProductBySlug", "getCategoryTree");
        assertThat(contract.responses())
                .contains(
                        new DocumentedResponse(
                                "listProducts", 200, "application/json", "/components/schemas/ProductPage"),
                        new DocumentedResponse(
                                "getProduct", 404, "application/problem+json", "/components/schemas/Problem"));
        assertThat(contract.responses())
                .filteredOn(r -> r.operationId().equals("getCategoryTree"))
                .extracting(DocumentedResponse::status)
                .containsExactlyInAnyOrder(200, 500);
    }

    @Test
    void theContractsOwnExamplesAreValid() {
        JsonNode firstPage = contract.node(
                "/paths/~1api~1v1~1products/get/responses/200/content/application~1json/examples/firstPage/value");
        JsonNode detail = contract.node("/components/examples/ProductDetailFryingPan/value");
        JsonNode tree = contract.node(
                "/paths/~1api~1v1~1categories/get/responses/200/content/application~1json/examples/tree/value");
        JsonNode badRequest = contract.node(
                "/components/responses/BadRequest/content/application~1problem+json/examples/validationError/value");

        assertThat(contract.validate("listProducts", 200, "application/json", firstPage))
                .isEmpty();
        assertThat(contract.validate("getProduct", 200, "application/json;charset=UTF-8", detail))
                .isEmpty();
        assertThat(contract.validate("getCategoryTree", 200, "application/json", tree))
                .isEmpty();
        assertThat(contract.validate("listProducts", 400, "application/problem+json", badRequest))
                .isEmpty();
    }

    @Test
    void rejectsBodiesStatusesAndMediaTypesTheContractDoesNotDocument() {
        ObjectNode detail = (ObjectNode) contract.node("/components/examples/ProductDetailFryingPan/value")
                .deepCopy();
        detail.putNull("brand"); // optional members are omitted, never null
        ((ObjectNode) detail.get("price")).put("amount", "1299.9"); // two fraction digits
        detail.put("createdAt", "yesterday"); // date-time format assertion

        assertThat(contract.validate("getProduct", 200, "application/json", detail))
                .hasSize(3);
        assertThat(contract.validate("getCategoryTree", 404, "application/problem+json", detail))
                .singleElement()
                .asString()
                .contains("documents 0 bodies");
        JsonNode problem = contract.node("/components/schemas/Problem/examples/0");
        assertThat(contract.validate("getProduct", 404, "application/json", problem))
                .singleElement()
                .asString()
                .contains("is not the documented application/problem+json");
    }

    @Test
    void failsFastOnComposedParameterSchemas() {
        ContractValidation composed = ContractValidation.load("contract-validation/composed-parameter.yaml");

        assertThatThrownBy(composed::parameters)
                .isInstanceOf(IllegalStateException.class)
                .hasMessageContaining("listThings parameter size uses 'allOf'");
    }

    @Test
    void failsFastOnRefWithSiblingConstraints() {
        ContractValidation siblings = ContractValidation.load("contract-validation/ref-with-siblings.yaml");

        assertThatThrownBy(siblings::parameters)
                .isInstanceOf(IllegalStateException.class)
                .hasMessageContaining("getThing parameter q has 'maxLength' next to '$ref'");
    }

    @Test
    void readsPathItemLevelParameters() {
        ContractValidation pathLevel = ContractValidation.load("contract-validation/path-level-parameter.yaml");

        assertThat(pathLevel.parameters())
                .containsExactlyInAnyOrder(
                        new Parameter("getThing", "thingId", "path", Set.of("format")),
                        new Parameter("getThing", "q", "query", Set.of("maxLength")));
    }

    @Test
    void listsTheConstraintsOfEveryParameter() {
        assertThat(contract.parameters())
                .contains(
                        new Parameter("listProducts", "categoryId", "query", Set.of("format")),
                        new Parameter("listProducts", "minPrice", "query", Set.of("pattern")),
                        new Parameter("listProducts", "page", "query", Set.of("type", "format", "minimum", "maximum")),
                        new Parameter("listProducts", "sort", "query", Set.of("enum")),
                        new Parameter("getProduct", "productId", "path", Set.of("format")),
                        new Parameter("getProductBySlug", "slug", "path", Set.of("pattern", "minLength", "maxLength")));
    }
}
