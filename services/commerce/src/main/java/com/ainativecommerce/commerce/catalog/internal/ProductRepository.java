package com.ainativecommerce.commerce.catalog.internal;

import java.util.Optional;
import java.util.UUID;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;

interface ProductRepository extends JpaRepository<Product, UUID> {

    @Query("select p from Product p where p.sku = :sku")
    Optional<Product> findBySku(String sku);
}
