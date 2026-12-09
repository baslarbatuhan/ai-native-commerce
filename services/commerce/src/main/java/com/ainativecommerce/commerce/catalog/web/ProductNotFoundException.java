package com.ainativecommerce.commerce.catalog.web;

import org.springframework.http.HttpStatus;
import org.springframework.web.ErrorResponseException;

/** No active product matches the request (unknown, or {@code INACTIVE}): a not-found problem. */
class ProductNotFoundException extends ErrorResponseException {

    private ProductNotFoundException(String detail) {
        super(HttpStatus.NOT_FOUND, Problems.notFound(detail), null);
    }

    static ProductNotFoundException byId(Object id) {
        return new ProductNotFoundException("No active product with id " + id + ".");
    }

    static ProductNotFoundException bySlug(String slug) {
        return new ProductNotFoundException("No active product with slug " + slug + ".");
    }
}
