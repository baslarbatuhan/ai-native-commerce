package com.ainativecommerce.commerce.catalog.web;

import com.ainativecommerce.commerce.catalog.internal.ProductSort;
import java.util.UUID;
import org.jspecify.annotations.Nullable;
import org.springframework.core.MethodParameter;
import org.springframework.util.StringUtils;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestParam;

/** Maps a controller method parameter to the name and location ({@code query}/{@code path}) the client sent. */
final class RequestParameters {

    private RequestParameters() {}

    /** The invalid-parameter entry for {@code parameter}, or {@code null} if it is not a query or path parameter. */
    static @Nullable InvalidParam invalid(MethodParameter parameter, String reason) {
        RequestParam query = parameter.getParameterAnnotation(RequestParam.class);
        if (query != null) {
            return new InvalidParam(nameOf(query.name(), parameter), InvalidParam.QUERY, reason);
        }
        PathVariable path = parameter.getParameterAnnotation(PathVariable.class);
        if (path != null) {
            return new InvalidParam(nameOf(path.name(), parameter), InvalidParam.PATH, reason);
        }
        return null;
    }

    /** Reason for a value that could not be converted to the parameter's type. */
    static String conversionFailure(@Nullable Class<?> requiredType) {
        if (requiredType == null) {
            return "has an invalid value";
        }
        if (requiredType == ProductSort.class) {
            return "must be one of " + String.join(", ", ProductSort.parameterValues());
        }
        if (requiredType == UUID.class) {
            return "must be a UUID";
        }
        if (requiredType == int.class || requiredType == Integer.class) {
            return "must be an integer";
        }
        return "has an invalid value";
    }

    private static String nameOf(String annotated, MethodParameter parameter) {
        if (StringUtils.hasText(annotated)) {
            return annotated;
        }
        String name = parameter.getParameterName();
        return name == null ? "arg" + parameter.getParameterIndex() : name;
    }
}
