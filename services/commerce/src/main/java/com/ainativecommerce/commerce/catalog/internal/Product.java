package com.ainativecommerce.commerce.catalog.internal;

import com.ainativecommerce.commerce.catalog.ProductImage;
import com.ainativecommerce.commerce.catalog.ProductStatus;
import com.ainativecommerce.commerce.shared.LocalizedText;
import com.ainativecommerce.commerce.shared.LocalizedTextList;
import com.ainativecommerce.commerce.shared.Money;
import com.ainativecommerce.commerce.shared.UuidV7;
import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.EnumType;
import jakarta.persistence.Enumerated;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import jakarta.persistence.Version;
import java.math.BigDecimal;
import java.time.Instant;
import java.util.Currency;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.UUID;
import org.hibernate.annotations.JdbcTypeCode;
import org.hibernate.type.SqlTypes;
import org.jspecify.annotations.Nullable;

/**
 * A catalog product. Its identity for imports is the {@code sku}; the category is referenced by id only (no JPA
 * association), so loading a product never pulls in other rows implicitly.
 */
@Entity
@Table(name = "product")
public class Product {

    @Id
    private UUID id;

    @Column(name = "sku", nullable = false, unique = true, updatable = false)
    private String sku;

    @Enumerated(EnumType.STRING)
    @Column(name = "status", nullable = false)
    private ProductStatus status;

    @Column(name = "category_id", nullable = false)
    private UUID categoryId;

    @Column(name = "name_en", nullable = false)
    private String nameEn;

    @Column(name = "name_tr", nullable = false)
    private String nameTr;

    @Column(name = "description_en")
    private @Nullable String descriptionEn;

    @Column(name = "description_tr")
    private @Nullable String descriptionTr;

    @Column(name = "highlights_en", nullable = false)
    private String[] highlightsEn;

    @Column(name = "highlights_tr", nullable = false)
    private String[] highlightsTr;

    @Column(name = "brand")
    private @Nullable String brand;

    @JdbcTypeCode(SqlTypes.JSON)
    @Column(name = "attributes", nullable = false)
    private Map<String, LocalizedText> attributes;

    @Column(name = "price_amount", nullable = false, precision = 12, scale = 2)
    private BigDecimal priceAmount;

    @JdbcTypeCode(SqlTypes.CHAR)
    @Column(name = "currency", nullable = false, length = 3)
    private String currency;

    @Column(name = "stock_quantity", nullable = false)
    private int stockQuantity;

    @JdbcTypeCode(SqlTypes.JSON)
    @Column(name = "images", nullable = false)
    private List<ProductImage> images;

    @Column(name = "slug_en", nullable = false, unique = true)
    private String slugEn;

    @Column(name = "slug_tr", nullable = false, unique = true)
    private String slugTr;

    @Column(name = "created_at", nullable = false, updatable = false)
    private Instant createdAt;

    @Column(name = "updated_at", nullable = false)
    private Instant updatedAt;

    @Version
    @Column(name = "version", nullable = false)
    private @Nullable Long version;

    protected Product() {}

    static Product create(ProductContent content, Instant now) {
        Product product = new Product();
        product.id = UuidV7.generate();
        product.sku = content.sku();
        product.createdAt = now;
        product.apply(content, now);
        return product;
    }

    /**
     * Applies new content. Returns {@code false} and changes nothing when the content equals the stored content
     * (change detection); otherwise the caller must flush so the version is bumped before the event is published.
     */
    boolean update(ProductContent content, Instant now) {
        if (!sku.equals(content.sku())) {
            throw new IllegalArgumentException("SKU is immutable: " + sku + " != " + content.sku());
        }
        if (content().equals(content)) {
            return false;
        }
        apply(content, now);
        return true;
    }

    private void apply(ProductContent content, Instant now) {
        this.status = content.status();
        this.categoryId = content.categoryId();
        this.nameEn = content.name().en();
        this.nameTr = content.name().tr();
        LocalizedText description = content.description();
        this.descriptionEn = description == null ? null : description.en();
        this.descriptionTr = description == null ? null : description.tr();
        this.highlightsEn = content.highlights().en().toArray(String[]::new);
        this.highlightsTr = content.highlights().tr().toArray(String[]::new);
        this.brand = content.brand();
        this.attributes = content.attributes();
        this.priceAmount = content.price().amount();
        this.currency = content.price().currencyCode();
        this.stockQuantity = content.stockQuantity();
        this.images = content.images();
        this.slugEn = Slugger.productSlug(content.name().en(), sku);
        this.slugTr = Slugger.productSlug(content.name().tr(), sku);
        this.updatedAt = now;
    }

    /** The stored content, normalized like an incoming import so the two can be compared. */
    ProductContent content() {
        return new ProductContent(
                sku,
                status,
                categoryId,
                name(),
                description(),
                highlights(),
                brand,
                attributes,
                price(),
                stockQuantity,
                images);
    }

    public UUID id() {
        return id;
    }

    public String sku() {
        return sku;
    }

    public ProductStatus status() {
        return status;
    }

    public UUID categoryId() {
        return categoryId;
    }

    public LocalizedText name() {
        return LocalizedText.of(nameEn, nameTr);
    }

    public @Nullable LocalizedText description() {
        return descriptionEn == null || descriptionTr == null ? null : LocalizedText.of(descriptionEn, descriptionTr);
    }

    public LocalizedTextList highlights() {
        return new LocalizedTextList(List.of(highlightsEn), List.of(highlightsTr));
    }

    public @Nullable String brand() {
        return brand;
    }

    public Map<String, LocalizedText> attributes() {
        return attributes == null ? Map.of() : Map.copyOf(attributes);
    }

    public Money price() {
        return new Money(priceAmount, Currency.getInstance(currency));
    }

    public int stockQuantity() {
        return stockQuantity;
    }

    public List<ProductImage> images() {
        return images == null ? List.of() : List.copyOf(images);
    }

    public LocalizedText slug() {
        return LocalizedText.of(slugEn, slugTr);
    }

    public Instant createdAt() {
        return createdAt;
    }

    public Instant updatedAt() {
        return updatedAt;
    }

    /**
     * The optimistic-lock version, {@code null} until the product is persisted. Spring Data reads it to tell new
     * entities (persist) from stored ones (merge), so it must not throw.
     */
    public @Nullable Long version() {
        return version;
    }

    /** The version of a persisted (and flushed) product. */
    long persistedVersion() {
        return Objects.requireNonNull(version, "version is assigned on persist");
    }
}
