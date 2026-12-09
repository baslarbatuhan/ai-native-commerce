package com.ainativecommerce.commerce.catalog.web;

import static org.assertj.core.api.Assertions.assertThat;

import com.ainativecommerce.commerce.catalog.internal.ContractValidation;
import io.micrometer.tracing.Tracer;
import java.util.List;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.support.StaticListableBeanFactory;
import org.springframework.mock.web.MockHttpServletResponse;
import org.springframework.test.web.servlet.assertj.MockMvcTester;
import org.springframework.test.web.servlet.assertj.MvcTestResult;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/**
 * Problem rendering for failures the API cannot be made to produce on purpose: an unexpected exception becomes the
 * contract's internal-error problem (without leaking the exception), and Spring MVC's own errors keep their status.
 */
class ProblemDetailsAdviceTest {

    private final JsonMapper json = JsonMapper.builder().build();

    private final MockMvcTester mvc = MockMvcTester.of(
            List.of(new FailingController()),
            builder -> builder.setControllerAdvice(
                            new ProblemDetailsAdvice(new StaticListableBeanFactory().getBeanProvider(Tracer.class)))
                    .build());

    @Test
    void anUnexpectedExceptionIsAnInternalErrorProblem() {
        MvcTestResult result = mvc.get().uri("/boom").exchange();
        MockHttpServletResponse response = result.getResponse();
        JsonNode body = json.readTree(response.getContentAsByteArray());

        assertThat(response.getStatus()).isEqualTo(500);
        assertThat(response.getContentType()).isEqualTo("application/problem+json");
        assertThat(body.get("type").asString()).isEqualTo("https://ai-native-commerce.example/problems/internal-error");
        assertThat(body.get("title").asString()).isEqualTo("Internal server error");
        assertThat(body.get("instance").asString()).isEqualTo("/boom");
        assertThat(body.toString()).doesNotContain("secret detail");
        assertThat(body.has("traceId"))
                .as("no current span: omitted, never null")
                .isFalse();
        for (String operationId : ContractValidation.commerceApi().operationIds()) {
            assertThat(ContractValidation.commerceApi().validate(operationId, 500, response.getContentType(), body))
                    .as(operationId)
                    .isEmpty();
        }
    }

    @Test
    void springMvcErrorsKeepTheirStatusAsProblems() {
        MvcTestResult result = mvc.post().uri("/boom").exchange();
        JsonNode body = json.readTree(result.getResponse().getContentAsByteArray());

        assertThat(result.getResponse().getStatus()).isEqualTo(405);
        assertThat(result.getResponse().getContentType()).isEqualTo("application/problem+json");
        assertThat(body.has("type"))
                .as("about:blank is serialized by omission (RFC 9457)")
                .isFalse();
        assertThat(body.get("status").asInt()).isEqualTo(405);
        assertThat(body.get("title").asString()).isEqualTo("Method Not Allowed");
        assertThat(body.get("instance").asString()).isEqualTo("/boom");
    }

    @RestController
    static class FailingController {

        @GetMapping("/boom")
        String boom() {
            throw new IllegalStateException("secret detail");
        }
    }
}
