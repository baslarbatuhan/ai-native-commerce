package com.ainativecommerce.commerce.catalog;

import java.util.List;

/**
 * The catalog's internal write path (ADR-0004): idempotent upserts keyed by category {@code key} and product
 * {@code sku}. It is a Java-only module API; there is no public write endpoint in Phase 1.
 *
 * <p>Every product create or content change bumps the product's version, publishes {@link ProductUpserted} and
 * writes exactly one {@code catalog.product.upserted} outbox row in the same transaction. An upsert whose content
 * equals the stored product changes nothing and emits nothing.
 */
public interface CatalogImport {

    /**
     * Imports a whole batch. The batch is validated first (currency, duplicate keys and SKUs, parent keys present in
     * the batch, category slug collisions against the batch and the stored categories, product category keys), and
     * nothing is written if any check fails. Categories are then upserted in one transaction, by key depth, and each
     * product in its own transaction.
     *
     * @throws CatalogImportException if the batch is invalid; nothing has been written in that case
     */
    ImportReport importCatalog(CatalogImportBatch batch);

    /**
     * Upserts categories in one transaction. Same checks as {@link #importCatalog} for the categories: each parent
     * key must be in {@code categories}.
     */
    List<UpsertResult> upsertCategories(List<CategoryImport> categories);

    /** Upserts one product in its own transaction. Its {@code categoryKey} must refer to a stored category. */
    UpsertResult upsertProduct(ProductImport product);
}
