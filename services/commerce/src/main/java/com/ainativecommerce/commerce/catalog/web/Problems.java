package com.ainativecommerce.commerce.catalog.web;

import java.net.URI;
import java.util.List;
import org.springframework.http.HttpStatus;
import org.springframework.http.ProblemDetail;

/**
 * The problem types of {@code contracts/commerce.yaml} (RFC 9457). Type URIs are identifiers only: {@code .example}
 * is a reserved TLD, so they never resolve (ADR-0008).
 */
final class Problems {

    static final URI VALIDATION_ERROR = URI.create("https://ai-native-commerce.example/problems/validation-error");
    static final URI NOT_FOUND = URI.create("https://ai-native-commerce.example/problems/not-found");
    static final URI INTERNAL_ERROR = URI.create("https://ai-native-commerce.example/problems/internal-error");

    /** Extension member with the invalid parameters of a validation error. */
    static final String ERRORS = "errors";

    /** Extension member with the W3C trace id of the request. */
    static final String TRACE_ID = "traceId";

    private Problems() {}

    static ProblemDetail validationError(List<InvalidParam> errors) {
        ProblemDetail problem = ProblemDetail.forStatus(HttpStatus.BAD_REQUEST);
        problem.setType(VALIDATION_ERROR);
        problem.setTitle("Invalid request parameters");
        problem.setDetail(
                errors.size() == 1
                        ? "1 request parameter is invalid."
                        : errors.size() + " request parameters are invalid.");
        problem.setProperty(ERRORS, List.copyOf(errors));
        return problem;
    }

    static ProblemDetail notFound(String detail) {
        ProblemDetail problem = ProblemDetail.forStatusAndDetail(HttpStatus.NOT_FOUND, detail);
        problem.setType(NOT_FOUND);
        problem.setTitle("Resource not found");
        return problem;
    }

    static ProblemDetail internalError() {
        ProblemDetail problem = ProblemDetail.forStatusAndDetail(
                HttpStatus.INTERNAL_SERVER_ERROR, "An unexpected error occurred. Quote the traceId when reporting it.");
        problem.setType(INTERNAL_ERROR);
        problem.setTitle("Internal server error");
        return problem;
    }
}
