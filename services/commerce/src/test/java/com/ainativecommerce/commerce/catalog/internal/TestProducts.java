package com.ainativecommerce.commerce.catalog.internal;

import com.ainativecommerce.commerce.catalog.CategoryImport;
import com.ainativecommerce.commerce.catalog.ProductImage;
import com.ainativecommerce.commerce.catalog.ProductImport;
import com.ainativecommerce.commerce.catalog.ProductStatus;
import com.ainativecommerce.commerce.shared.LocalizedText;
import com.ainativecommerce.commerce.shared.LocalizedTextList;
import com.ainativecommerce.commerce.shared.Money;
import java.security.SecureRandom;
import java.util.List;
import java.util.Locale;
import java.util.Map;

/**
 * Test data builders. Integration tests share one database, so every key, SKU and category name carries a random
 * token: tests never collide on unique columns or category slugs.
 */
public final class TestProducts {

    private static final SecureRandom RANDOM = new SecureRandom();
    private static final String ALPHABET = "abcdefghijklmnopqrstuvwxyz0123456789";

    private TestProducts() {}

    /** A random lowercase alphanumeric token, unique enough for one test run. */
    public static String token() {
        StringBuilder sb = new StringBuilder("t");
        for (int i = 0; i < 9; i++) {
            sb.append(ALPHABET.charAt(RANDOM.nextInt(ALPHABET.length())));
        }
        return sb.toString();
    }

    public static CategoryImport category(String key, String nameEn, String nameTr) {
        return new CategoryImport(key, 0, LocalizedText.of(nameEn, nameTr));
    }

    /** A category whose names (and therefore slugs) contain {@code token}. */
    public static CategoryImport category(String key, String token) {
        String leaf = key.substring(key.lastIndexOf('/') + 1);
        return category(key, "Cat " + leaf + " " + token, "Kategori " + leaf + " " + token);
    }

    public static String sku(String token, int n) {
        return (token + n).toUpperCase(Locale.ROOT);
    }

    /** A complete product with every optional member set. */
    public static ProductImport fullProduct(String sku, String categoryKey) {
        return new ProductImport(
                sku,
                categoryKey,
                ProductStatus.ACTIVE,
                LocalizedText.of("Kuzina Non-Stick Frying Pan, 28 cm", "Kuzina Yapışmaz Kızartma Tavası, 28 cm"),
                LocalizedText.of("Aluminium frying pan.", "Alüminyum tava."),
                new LocalizedTextList(
                        List.of("28 cm diameter", "Dishwasher safe"),
                        List.of("28 cm çap", "Bulaşık makinesinde yıkanabilir")),
                "Kuzina",
                Map.of(
                        "color", LocalizedText.of("Black", "Siyah"),
                        "material", LocalizedText.of("Aluminium", "Alüminyum")),
                Money.of("1299.90", "TRY"),
                42,
                List.of(
                        new ProductImage("https://example.com/images/a.jpg", 256, 256),
                        new ProductImage("https://example.com/images/b.jpg", null, null)));
    }

    /** A product with only the required members. */
    public static ProductImport minimalProduct(String sku, String categoryKey) {
        return new ProductImport(
                sku,
                categoryKey,
                null,
                LocalizedText.of("Plain Saucepan", "Sade Tencere"),
                null,
                null,
                null,
                null,
                Money.of("849.50", "TRY"),
                0,
                null);
    }

    public static ProductImport withStock(ProductImport p, int stockQuantity) {
        return new ProductImport(
                p.sku(),
                p.categoryKey(),
                p.status(),
                p.name(),
                p.description(),
                p.highlights(),
                p.brand(),
                p.attributes(),
                p.price(),
                stockQuantity,
                p.images());
    }

    public static ProductImport withStatus(ProductImport p, ProductStatus status) {
        return new ProductImport(
                p.sku(),
                p.categoryKey(),
                status,
                p.name(),
                p.description(),
                p.highlights(),
                p.brand(),
                p.attributes(),
                p.price(),
                p.stockQuantity(),
                p.images());
    }

    public static ProductImport withCategory(ProductImport p, String categoryKey) {
        return new ProductImport(
                p.sku(),
                categoryKey,
                p.status(),
                p.name(),
                p.description(),
                p.highlights(),
                p.brand(),
                p.attributes(),
                p.price(),
                p.stockQuantity(),
                p.images());
    }

    public static ProductImport withPrice(ProductImport p, Money price) {
        return new ProductImport(
                p.sku(),
                p.categoryKey(),
                p.status(),
                p.name(),
                p.description(),
                p.highlights(),
                p.brand(),
                p.attributes(),
                price,
                p.stockQuantity(),
                p.images());
    }
}
