package com.ainativecommerce.commerce.catalog.web;

import static com.ainativecommerce.commerce.catalog.internal.TestProducts.category;
import static com.ainativecommerce.commerce.catalog.internal.TestProducts.fullProduct;
import static com.ainativecommerce.commerce.catalog.internal.TestProducts.minimalProduct;
import static com.ainativecommerce.commerce.catalog.internal.TestProducts.sku;
import static com.ainativecommerce.commerce.catalog.internal.TestProducts.token;
import static com.ainativecommerce.commerce.catalog.internal.TestProducts.withPrice;
import static com.ainativecommerce.commerce.catalog.internal.TestProducts.withStatus;
import static com.ainativecommerce.commerce.catalog.internal.TestProducts.withStock;

import com.ainativecommerce.commerce.catalog.CatalogImport;
import com.ainativecommerce.commerce.catalog.CatalogImportBatch;
import com.ainativecommerce.commerce.catalog.ProductStatus;
import com.ainativecommerce.commerce.shared.Money;
import java.util.List;
import java.util.UUID;
import org.springframework.jdbc.core.simple.JdbcClient;

/**
 * A small catalog with a unique token, imported through the write path. The database is shared between ITs, so tests
 * filter by {@link #root} to see only these products.
 *
 * <pre>
 * root            D (999.99)
 * ├── c1          B (250.50, out of stock, minimal), E (300.00, INACTIVE)
 * │   └── g       A (100.00, full: brand, images, description, attributes)
 * └── c2          C (250.50)
 * </pre>
 *
 * Products are imported in the order A, B, C, D, E.
 */
final class CatalogFixture {

    final String token = token();
    final String rootKey = token;
    final String c1Key = token + "/c1";
    final String gKey = token + "/c1/g";
    final String c2Key = token + "/c2";
    final String skuA = sku(token, 1);
    final String skuB = sku(token, 2);
    final String skuC = sku(token, 3);
    final String skuD = sku(token, 4);
    final String skuE = sku(token, 5);

    UUID root;
    UUID c1;
    UUID g;
    UUID c2;
    UUID a;
    UUID b;
    UUID c;
    UUID d;
    UUID e;

    CatalogFixture importInto(CatalogImport catalogImport, JdbcClient jdbc) {
        catalogImport.importCatalog(new CatalogImportBatch(
                List.of(
                        category(rootKey, token),
                        category(c1Key, token),
                        category(gKey, token),
                        category(c2Key, token)),
                List.of(
                        withPrice(fullProduct(skuA, gKey), Money.of("100.00", "TRY")),
                        withPrice(minimalProduct(skuB, c1Key), Money.of("250.50", "TRY")),
                        withStock(withPrice(minimalProduct(skuC, c2Key), Money.of("250.50", "TRY")), 3),
                        withStock(withPrice(minimalProduct(skuD, rootKey), Money.of("999.99", "TRY")), 1),
                        withStatus(
                                withStock(withPrice(minimalProduct(skuE, c1Key), Money.of("300.00", "TRY")), 9),
                                ProductStatus.INACTIVE))));
        root = categoryId(jdbc, rootKey);
        c1 = categoryId(jdbc, c1Key);
        g = categoryId(jdbc, gKey);
        c2 = categoryId(jdbc, c2Key);
        a = productId(jdbc, skuA);
        b = productId(jdbc, skuB);
        c = productId(jdbc, skuC);
        d = productId(jdbc, skuD);
        e = productId(jdbc, skuE);
        return this;
    }

    String slugEn(JdbcClient jdbc, UUID product) {
        return jdbc.sql("SELECT slug_en FROM commerce.product WHERE id = ?")
                .param(product)
                .query(String.class)
                .single();
    }

    String slugTr(JdbcClient jdbc, UUID product) {
        return jdbc.sql("SELECT slug_tr FROM commerce.product WHERE id = ?")
                .param(product)
                .query(String.class)
                .single();
    }

    private static UUID categoryId(JdbcClient jdbc, String key) {
        return jdbc.sql("SELECT id FROM commerce.category WHERE key = ?")
                .param(key)
                .query(UUID.class)
                .single();
    }

    private static UUID productId(JdbcClient jdbc, String sku) {
        return jdbc.sql("SELECT id FROM commerce.product WHERE sku = ?")
                .param(sku)
                .query(UUID.class)
                .single();
    }
}
