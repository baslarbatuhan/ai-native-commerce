package com.ainativecommerce.commerce.catalog.internal;

import com.ainativecommerce.commerce.shared.LocalizedText;
import com.ainativecommerce.commerce.shared.UuidV7;
import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import jakarta.persistence.Version;
import java.time.Instant;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.UUID;
import org.jspecify.annotations.Nullable;

/**
 * A catalog category. Its identity is the import {@code key}; its parent is derived from the key prefix and never
 * changes, so {@code path} (ids from the root to this category, inclusive) is fixed at creation.
 */
@Entity
@Table(name = "category")
public class Category {

    @Id
    private UUID id;

    @Column(name = "key", nullable = false, unique = true, updatable = false)
    private String key;

    @Column(name = "parent_id", updatable = false)
    private @Nullable UUID parentId;

    @Column(name = "path", nullable = false, updatable = false)
    private UUID[] path;

    @Column(name = "position", nullable = false)
    private int position;

    @Column(name = "name_en", nullable = false)
    private String nameEn;

    @Column(name = "name_tr", nullable = false)
    private String nameTr;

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

    protected Category() {}

    private Category(String key, @Nullable Category parent, Instant now) {
        this.id = UuidV7.generate();
        this.key = key;
        this.parentId = parent == null ? null : parent.id;
        List<UUID> ids = new ArrayList<>(parent == null ? List.of() : parent.path());
        ids.add(this.id);
        this.path = ids.toArray(UUID[]::new);
        this.createdAt = now;
        this.updatedAt = now;
    }

    static Category create(String key, @Nullable Category parent, int position, LocalizedText name, Instant now) {
        Category category = new Category(key, parent, now);
        category.position = position;
        category.applyName(name);
        return category;
    }

    /**
     * Applies a new position and name; returns {@code false} (and changes nothing) if both are unchanged and the
     * stored slugs are the ones the name yields (so released placeholder slugs are always replaced).
     */
    boolean update(int position, LocalizedText name, Instant now) {
        if (this.position == position && name().equals(name) && !slugsChangeFor(name)) {
            return false;
        }
        this.position = position;
        applyName(name);
        this.updatedAt = now;
        return true;
    }

    /** Whether applying {@code name} would change either stored slug. */
    boolean slugsChangeFor(LocalizedText name) {
        return !slugEn.equals(Slugger.categorySlug(name.en())) || !slugTr.equals(Slugger.categorySlug(name.tr()));
    }

    /**
     * Replaces both slugs with placeholders that are unique per row ({@code tmp-en-<id>}, {@code tmp-tr-<id>}), so
     * that, once flushed, the old slugs are free for other rows in the same transaction. The caller must apply the
     * real name before the transaction commits.
     */
    void releaseSlugs() {
        this.slugEn = "tmp-en-" + id;
        this.slugTr = "tmp-tr-" + id;
    }

    private void applyName(LocalizedText name) {
        this.nameEn = name.en();
        this.nameTr = name.tr();
        this.slugEn = Slugger.categorySlug(name.en());
        this.slugTr = Slugger.categorySlug(name.tr());
    }

    public UUID id() {
        return id;
    }

    public String key() {
        return key;
    }

    public @Nullable UUID parentId() {
        return parentId;
    }

    /** Category ids from the root to this category (inclusive). */
    public List<UUID> path() {
        return Arrays.asList(path.clone());
    }

    public int position() {
        return position;
    }

    public LocalizedText name() {
        return LocalizedText.of(nameEn, nameTr);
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
     * The optimistic-lock version, {@code null} until the category is persisted. Spring Data reads it to tell new
     * entities (persist) from stored ones (merge), so it must not throw.
     */
    public @Nullable Long version() {
        return version;
    }
}
