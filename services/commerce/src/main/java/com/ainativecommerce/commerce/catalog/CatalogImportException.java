package com.ainativecommerce.commerce.catalog;

import java.util.List;

/** An import was rejected before anything was written. {@link #problems()} lists every problem found. */
public class CatalogImportException extends RuntimeException {

    private final List<String> problems;

    public CatalogImportException(List<String> problems) {
        super("Catalog import rejected (" + problems.size() + " problem(s)): " + String.join("; ", problems));
        this.problems = List.copyOf(problems);
    }

    public CatalogImportException(String problem) {
        this(List.of(problem));
    }

    public List<String> problems() {
        return problems;
    }
}
