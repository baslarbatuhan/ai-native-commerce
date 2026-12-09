package com.ainativecommerce.commerce.catalog.internal;

import static com.ainativecommerce.commerce.catalog.internal.TestProducts.fullProduct;
import static com.ainativecommerce.commerce.catalog.internal.TestProducts.minimalProduct;
import static org.assertj.core.api.Assertions.assertThat;

import com.ainativecommerce.commerce.catalog.ProductImage;
import com.ainativecommerce.commerce.catalog.ProductImport;
import com.ainativecommerce.commerce.catalog.ProductStatus;
import com.ainativecommerce.commerce.shared.LocalizedText;
import com.ainativecommerce.commerce.shared.LocalizedTextList;
import com.ainativecommerce.commerce.shared.Money;
import java.time.Instant;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import org.junit.jupiter.api.Test;

/** Change detection: an upsert writes (and emits) only when the normalized content differs from the stored one. */
class ChangeDetectionTest {

    private static final UUID CATEGORY = UUID.fromString("0193f0a0-0000-7000-8000-000000000002");
    private static final Instant T0 = Instant.parse("2026-12-09T10:00:00Z");
    private static final Instant T1 = Instant.parse("2026-12-09T11:00:00Z");

    private static ProductContent content(ProductImport p) {
        return ProductContent.from(p, CATEGORY);
    }

    @Test
    void identicalContentIsUnchanged() {
        Product product = Product.create(content(fullProduct("SKU1", "c")), T0);

        assertThat(product.update(content(fullProduct("SKU1", "c")), T1)).isFalse();
        assertThat(product.updatedAt()).isEqualTo(T0);
    }

    @Test
    void storedContentRoundTripsToTheSameValue() {
        ProductContent incoming = content(fullProduct("SKU1", "c"));
        assertThat(Product.create(incoming, T0).content()).isEqualTo(incoming);
    }

    @Test
    void missingOptionalMembersNormalizeToTheirDefaults() {
        ProductImport sparse = minimalProduct("SKU2", "c");
        ProductImport explicit = new ProductImport(
                "SKU2",
                "c",
                ProductStatus.ACTIVE,
                sparse.name(),
                null,
                LocalizedTextList.empty(),
                null,
                Map.of(),
                Money.of("849.5", "TRY"),
                0,
                List.of());

        assertThat(content(sparse)).isEqualTo(content(explicit));
    }

    @Test
    void attributeOrderDoesNotMatter() {
        ProductImport p = fullProduct("SKU1", "c");
        Map<String, LocalizedText> reversed = new LinkedHashMap<>();
        reversed.put("material", LocalizedText.of("Aluminium", "Alüminyum"));
        reversed.put("color", LocalizedText.of("Black", "Siyah"));
        ProductImport reordered = new ProductImport(
                p.sku(),
                p.categoryKey(),
                p.status(),
                p.name(),
                p.description(),
                p.highlights(),
                p.brand(),
                reversed,
                p.price(),
                p.stockQuantity(),
                p.images());

        assertThat(Product.create(content(p), T0).update(content(reordered), T1))
                .isFalse();
    }

    @Test
    void stockOnlyChangeIsDetected() {
        Product product = Product.create(content(fullProduct("SKU1", "c")), T0);

        assertThat(product.update(content(TestProducts.withStock(fullProduct("SKU1", "c"), 41)), T1))
                .isTrue();
        assertThat(product.stockQuantity()).isEqualTo(41);
        assertThat(product.updatedAt()).isEqualTo(T1);
    }

    @Test
    void statusOnlyChangeIsDetected() {
        Product product = Product.create(content(fullProduct("SKU1", "c")), T0);

        assertThat(product.update(
                        content(TestProducts.withStatus(fullProduct("SKU1", "c"), ProductStatus.INACTIVE)), T1))
                .isTrue();
        assertThat(product.status()).isEqualTo(ProductStatus.INACTIVE);
    }

    @Test
    void priceCategoryNameAndImageChangesAreDetected() {
        ProductImport base = fullProduct("SKU1", "c");
        Product product = Product.create(content(base), T0);

        assertThat(product.update(content(TestProducts.withPrice(base, Money.of("1299.91", "TRY"))), T1))
                .isTrue();
        assertThat(product.update(ProductContent.from(base, UUID.randomUUID()), T1))
                .isTrue();

        Product another = Product.create(content(base), T0);
        ProductImport renamed = new ProductImport(
                base.sku(),
                base.categoryKey(),
                base.status(),
                LocalizedText.of("New name", "Yeni ad"),
                base.description(),
                base.highlights(),
                base.brand(),
                base.attributes(),
                base.price(),
                base.stockQuantity(),
                base.images());
        assertThat(another.update(content(renamed), T1)).isTrue();
        assertThat(another.slug()).isEqualTo(LocalizedText.of("new-name-sku1", "yeni-ad-sku1"));

        Product third = Product.create(content(base), T0);
        ProductImport imageResized = new ProductImport(
                base.sku(),
                base.categoryKey(),
                base.status(),
                base.name(),
                base.description(),
                base.highlights(),
                base.brand(),
                base.attributes(),
                base.price(),
                base.stockQuantity(),
                List.of(new ProductImage("https://example.com/images/a.jpg", 512, 512)));
        assertThat(third.update(content(imageResized), T1)).isTrue();
    }

    @Test
    void createDerivesSlugsFromNameAndSku() {
        Product product = Product.create(content(fullProduct("B07KXQ9RZ4", "c")), T0);

        assertThat(product.slug())
                .isEqualTo(LocalizedText.of(
                        "kuzina-non-stick-frying-pan-28-cm-b07kxq9rz4",
                        "kuzina-yapismaz-kizartma-tavasi-28-cm-b07kxq9rz4"));
        assertThat(product.createdAt()).isEqualTo(T0);
        assertThat(product.updatedAt()).isEqualTo(T0);
    }
}
