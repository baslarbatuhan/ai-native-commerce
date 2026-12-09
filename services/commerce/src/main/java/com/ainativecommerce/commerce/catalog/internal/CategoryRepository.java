package com.ainativecommerce.commerce.catalog.internal;

import java.util.Collection;
import java.util.List;
import java.util.Optional;
import java.util.UUID;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;

interface CategoryRepository extends JpaRepository<Category, UUID> {

    @Query("select c from Category c where c.key = :key")
    Optional<Category> findByKey(String key);

    @Query("select c from Category c where c.key in :keys")
    List<Category> findAllByKeyIn(Collection<String> keys);

    /** Key and slugs of every stored category, for the importer's slug-collision check. */
    @Query("select new com.ainativecommerce.commerce.catalog.internal.CategorySlugs(c.key, c.slugEn, c.slugTr)"
            + " from Category c")
    List<CategorySlugs> findAllSlugs();
}
