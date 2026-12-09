package com.ainativecommerce.commerce.catalog.web;

import io.micrometer.tracing.Span;
import io.micrometer.tracing.Tracer;
import jakarta.servlet.http.HttpServletRequest;
import java.net.URI;
import java.util.ArrayList;
import java.util.List;
import java.util.regex.Pattern;
import org.jspecify.annotations.Nullable;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.TypeMismatchException;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.context.MessageSourceResolvable;
import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpStatus;
import org.springframework.http.HttpStatusCode;
import org.springframework.http.ProblemDetail;
import org.springframework.http.ResponseEntity;
import org.springframework.validation.method.ParameterValidationResult;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.RestControllerAdvice;
import org.springframework.web.context.request.NativeWebRequest;
import org.springframework.web.context.request.WebRequest;
import org.springframework.web.method.annotation.HandlerMethodValidationException;
import org.springframework.web.method.annotation.MethodArgumentTypeMismatchException;
import org.springframework.web.servlet.mvc.method.annotation.ResponseEntityExceptionHandler;
import org.springframework.web.servlet.resource.NoResourceFoundException;

/**
 * Renders every error as an RFC 9457 problem ({@code application/problem+json}) with the contract's problem types:
 * invalid query/path parameters become a {@code validation-error} with one {@code errors[]} entry per parameter,
 * unknown resources a {@code not-found}, and unexpected failures an {@code internal-error}. Every problem carries the
 * request path as {@code instance} and the W3C {@code traceId} of the request, so it can be found in Tempo.
 *
 * <p>Spring MVC's own exceptions for statuses the contract does not document (405, 406, 415, ...) keep the
 * {@code about:blank} type, which Spring serializes by omitting {@code type} (RFC 9457: an absent type means
 * {@code about:blank}). Every response the contract documents carries one of its own types.
 */
@RestControllerAdvice
class ProblemDetailsAdvice extends ResponseEntityExceptionHandler {

    private static final Logger log = LoggerFactory.getLogger(ProblemDetailsAdvice.class);
    private static final URI ABOUT_BLANK = URI.create("about:blank");
    private static final Pattern TRACE_ID = Pattern.compile("^[0-9a-f]{32}$");

    private final ObjectProvider<Tracer> tracer;

    ProblemDetailsAdvice(ObjectProvider<Tracer> tracer) {
        this.tracer = tracer;
    }

    /** Constraint violations of {@code @RequestParam} / {@code @PathVariable} values (Spring MVC method validation). */
    @Override
    protected @Nullable ResponseEntity<Object> handleHandlerMethodValidationException(
            HandlerMethodValidationException ex, HttpHeaders headers, HttpStatusCode status, WebRequest request) {
        if (ex.isForReturnValue()) {
            return super.handleHandlerMethodValidationException(ex, headers, status, request);
        }
        List<InvalidParam> errors = new ArrayList<>();
        for (ParameterValidationResult result : ex.getParameterValidationResults()) {
            for (MessageSourceResolvable error : result.getResolvableErrors()) {
                String reason = error.getDefaultMessage() == null ? "is invalid" : error.getDefaultMessage();
                InvalidParam param = RequestParameters.invalid(result.getMethodParameter(), reason);
                if (param != null) {
                    errors.add(param);
                }
            }
        }
        if (errors.isEmpty()) {
            return super.handleHandlerMethodValidationException(ex, headers, status, request);
        }
        return handleExceptionInternal(ex, Problems.validationError(errors), headers, HttpStatus.BAD_REQUEST, request);
    }

    /** Values that cannot be converted to the parameter type ({@code page=abc}, {@code categoryId=123}, ...). */
    @Override
    protected @Nullable ResponseEntity<Object> handleTypeMismatch(
            TypeMismatchException ex, HttpHeaders headers, HttpStatusCode status, WebRequest request) {
        if (ex instanceof MethodArgumentTypeMismatchException mismatch) {
            InvalidParam param = RequestParameters.invalid(
                    mismatch.getParameter(), RequestParameters.conversionFailure(mismatch.getRequiredType()));
            if (param != null) {
                return handleExceptionInternal(
                        ex, Problems.validationError(List.of(param)), headers, HttpStatus.BAD_REQUEST, request);
            }
        }
        return super.handleTypeMismatch(ex, headers, status, request);
    }

    /** A path no controller or static resource serves. */
    @Override
    protected @Nullable ResponseEntity<Object> handleNoResourceFoundException(
            NoResourceFoundException ex, HttpHeaders headers, HttpStatusCode status, WebRequest request) {
        return handleExceptionInternal(
                ex, Problems.notFound("No resource at " + path(request) + "."), headers, HttpStatus.NOT_FOUND, request);
    }

    /** Anything else is unexpected: log it with its trace and answer with an internal-error problem. */
    @ExceptionHandler(Exception.class)
    @Nullable
    ResponseEntity<Object> handleUnexpected(Exception ex, WebRequest request) {
        log.atError()
                .setCause(ex)
                .addKeyValue("path", path(request))
                .log("Unexpected error while handling {}", path(request));
        return handleExceptionInternal(
                ex, Problems.internalError(), new HttpHeaders(), HttpStatus.INTERNAL_SERVER_ERROR, request);
    }

    /** Every handler ends here: completes the problem with the contract type for its status, instance and traceId. */
    @Override
    protected @Nullable ResponseEntity<Object> handleExceptionInternal(
            Exception ex, @Nullable Object body, HttpHeaders headers, HttpStatusCode statusCode, WebRequest request) {
        ResponseEntity<Object> response = super.handleExceptionInternal(ex, body, headers, statusCode, request);
        if (response != null && response.getBody() instanceof ProblemDetail problem) {
            complete(problem, request);
        }
        return response;
    }

    private void complete(ProblemDetail problem, WebRequest request) {
        if (ABOUT_BLANK.equals(problem.getType())) {
            if (problem.getStatus() == HttpStatus.NOT_FOUND.value()) {
                problem.setType(Problems.NOT_FOUND);
                problem.setTitle("Resource not found");
            } else if (problem.getStatus() >= 500) {
                ProblemDetail internal = Problems.internalError();
                problem.setType(internal.getType());
                problem.setTitle(internal.getTitle());
                problem.setDetail(internal.getDetail());
            }
        }
        String path = path(request);
        if (path != null) {
            try {
                problem.setInstance(URI.create(path));
            } catch (IllegalArgumentException e) {
                problem.setInstance(null); // the raw request URI is not a valid URI reference: omit the member
            }
        }
        String traceId = currentTraceId();
        if (traceId != null) {
            problem.setProperty(Problems.TRACE_ID, traceId);
        }
    }

    private @Nullable String currentTraceId() {
        Tracer current = tracer.getIfAvailable();
        Span span = current == null ? null : current.currentSpan();
        if (span == null) {
            return null;
        }
        String traceId = span.context().traceId();
        return TRACE_ID.matcher(traceId).matches() ? traceId : null;
    }

    private static @Nullable String path(WebRequest request) {
        if (request instanceof NativeWebRequest nativeRequest) {
            HttpServletRequest servletRequest = nativeRequest.getNativeRequest(HttpServletRequest.class);
            if (servletRequest != null) {
                return servletRequest.getRequestURI();
            }
        }
        return null;
    }
}
