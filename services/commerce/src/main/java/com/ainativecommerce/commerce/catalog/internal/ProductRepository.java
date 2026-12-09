package com.ainativecommerce.commerce.catalog.internal;

import com.ainativecommerce.commerce.catalog.ProductStatus;
import java.util.List;
import java.util.Optional;
import java.util.UUID;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.JpaSpecificationExecutor;
import org.springframework.data.jpa.repository.Query;

interface ProductRepository extends JpaRepository<Product, UUID>, JpaSpecificationExecutor<Product> {

    @Query("select p from Product p where p.sku = :sku")
    Optional<Product> findBySku(String sku);

    @Query("select p from Product p where p.id = :id and p.status = :status")
    Optional<Product> findByIdAndStatus(UUID id, ProductStatus status);

    /** Product slugs are unique across both locales (ADR-0005), so at most one product matches. */
    @Query("select p from Product p where (p.slugEn = :slug or p.slugTr = :slug) and p.status = :status")
    Optional<Product> findBySlugAndStatus(String slug, ProductStatus status);

    /** Number of products with {@code status} per category (direct members only, no descendants). */
    @Query("select new com.ainativecommerce.commerce.catalog.internal.CategoryProductCount(p.categoryId, count(p))"
            + " from Product p where p.status = :status group by p.categoryId")
    List<CategoryProductCount> countByCategory(ProductStatus status);
}
