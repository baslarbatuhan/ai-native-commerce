package com.ainativecommerce.commerce.catalog.web;

import com.ainativecommerce.commerce.catalog.internal.CatalogQueries;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

/** The category tree of the public catalog read API ({@code getCategoryTree} in {@code contracts/commerce.yaml}). */
@RestController
@RequestMapping("/api/v1/categories")
class CategoryController {

    private final CatalogQueries queries;

    CategoryController(CatalogQueries queries) {
        this.queries = queries;
    }

    @GetMapping
    CategoryTreeResponse getCategoryTree() {
        return CategoryTreeResponse.of(queries.categoryTree());
    }
}
