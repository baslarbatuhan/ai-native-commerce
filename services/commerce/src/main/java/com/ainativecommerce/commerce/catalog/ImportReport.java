package com.ainativecommerce.commerce.catalog;

import java.util.Collection;

/** Counts of an import run, per outcome. */
public record ImportReport(
        int categoriesCreated,
        int categoriesUpdated,
        int categoriesUnchanged,
        int productsCreated,
        int productsUpdated,
        int productsUnchanged) {

    public static ImportReport of(Collection<UpsertResult> categories, Collection<UpsertResult> products) {
        return new ImportReport(
                count(categories, UpsertResult.CREATED),
                count(categories, UpsertResult.UPDATED),
                count(categories, UpsertResult.UNCHANGED),
                count(products, UpsertResult.CREATED),
                count(products, UpsertResult.UPDATED),
                count(products, UpsertResult.UNCHANGED));
    }

    private static int count(Collection<UpsertResult> results, UpsertResult result) {
        return (int) results.stream().filter(result::equals).count();
    }
}
