package com.ainativecommerce.commerce.catalog;

/** Outcome of one idempotent upsert. */
public enum UpsertResult {
    CREATED,
    UPDATED,
    UNCHANGED
}
