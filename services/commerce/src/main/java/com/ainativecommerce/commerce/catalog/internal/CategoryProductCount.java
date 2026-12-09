package com.ainativecommerce.commerce.catalog.internal;

import java.util.UUID;

/** Projection: the number of products directly in a category. */
record CategoryProductCount(UUID categoryId, long products) {}
