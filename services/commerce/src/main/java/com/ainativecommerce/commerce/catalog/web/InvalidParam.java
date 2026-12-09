package com.ainativecommerce.commerce.catalog.web;

import java.util.Objects;

/**
 * One invalid request parameter: {@code InvalidParam} of {@code contracts/commerce.yaml}, an entry of the
 * validation-error problem's {@code errors} member.
 *
 * @param name the parameter name as sent by the client
 * @param in {@code query} or {@code path}
 * @param reason human-readable reason (English)
 */
record InvalidParam(String name, String in, String reason) {

    static final String QUERY = "query";
    static final String PATH = "path";

    InvalidParam {
        Objects.requireNonNull(name, "name");
        Objects.requireNonNull(reason, "reason");
        if (!QUERY.equals(in) && !PATH.equals(in)) {
            throw new IllegalArgumentException("in must be query or path: " + in);
        }
    }

    static InvalidParam query(String name, String reason) {
        return new InvalidParam(name, QUERY, reason);
    }
}
