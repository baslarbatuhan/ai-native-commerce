package com.ainativecommerce.commerce.catalog.web;

import java.util.List;
import org.springframework.http.HttpStatus;
import org.springframework.web.ErrorResponseException;

/**
 * Request parameters that are individually valid but invalid together (e.g. {@code minPrice > maxPrice}). Rendered
 * as a validation-error problem with an {@code errors} entry per parameter.
 */
class InvalidParametersException extends ErrorResponseException {

    InvalidParametersException(List<InvalidParam> errors) {
        super(HttpStatus.BAD_REQUEST, Problems.validationError(errors), null);
    }
}
