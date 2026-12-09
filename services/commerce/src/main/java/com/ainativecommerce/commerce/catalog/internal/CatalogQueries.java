package com.ainativecommerce.commerce.catalog.internal;

import com.ainativecommerce.commerce.catalog.ProductStatus;
import jakarta.persistence.criteria.Predicate;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.UUID;
import java.util.function.Function;
import java.util.stream.Collectors;
import org.jspecify.annotations.Nullable;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.PageImpl;
import org.springframework.data.domain.PageRequest;
import org.springframework.data.jpa.domain.Specification;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/**
 * The catalog read path, used by {@code catalog.web}. Only {@code ACTIVE} products are visible. Every method runs in
 * one read-only transaction with explicit queries (entities reference each other by id, so nothing loads lazily).
 */
@Service
@Transactional(readOnly = true)
public class CatalogQueries {

    /** Largest page size the contract allows. */
    public static final int MAX_PAGE_SIZE = 100;

    private final ProductRepository products;
    private final CategoryRepository categories;

    CatalogQueries(ProductRepository products, CategoryRepository categories) {
        this.products = products;
        this.categories = categories;
    }

    /**
     * A page of active products. An unknown {@code categoryId} yields an empty page, and a page beyond the last one
     * an empty page with the real totals.
     *
     * @param page zero-based page index
     * @param size page size, 1 to {@value #MAX_PAGE_SIZE}
     */
    public Page<ProductListItem> listProducts(ProductFilter filter, ProductSort sort, int page, int size) {
        if (page < 0 || size < 1 || size > MAX_PAGE_SIZE) {
            throw new IllegalArgumentException("page must be >= 0 and size between 1 and " + MAX_PAGE_SIZE);
        }
        PageRequest pageRequest = PageRequest.of(page, size, sort.sort());
        @Nullable List<UUID> categoryIds = null;
        if (filter.categoryId() != null) {
            categoryIds = categories.findSubtreeIds(filter.categoryId());
            if (categoryIds.isEmpty()) {
                return new PageImpl<>(List.of(), pageRequest, 0);
            }
        }
        Page<Product> result = products.findAll(matching(filter, categoryIds), pageRequest);
        Map<UUID, Category> categoriesById = categoriesById(
                result.stream().map(Product::categoryId).distinct().toList());
        return result.map(product -> new ProductListItem(product, categoryOf(product, categoriesById)));
    }

    /** The active product with this id, with its category path. */
    public Optional<ProductDetails> findProduct(UUID id) {
        return products.findByIdAndStatus(id, ProductStatus.ACTIVE).map(this::details);
    }

    /** The active product whose English or Turkish slug is {@code slug}, with its category path. */
    public Optional<ProductDetails> findProductBySlug(String slug) {
        return products.findBySlugAndStatus(slug, ProductStatus.ACTIVE).map(this::details);
    }

    /** The whole category hierarchy with subtree counts of active products. */
    public List<CategoryTreeNode> categoryTree() {
        Map<UUID, Long> directCounts = products.countByCategory(ProductStatus.ACTIVE).stream()
                .collect(Collectors.toMap(CategoryProductCount::categoryId, CategoryProductCount::products));
        return CategoryTrees.build(categories.findAll(), directCounts);
    }

    private ProductDetails details(Product product) {
        Category category = categories
                .findById(product.categoryId())
                .orElseThrow(() -> new IllegalStateException(
                        "Category " + product.categoryId() + " of product " + product.id() + " does not exist"));
        List<UUID> pathIds = category.path();
        Map<UUID, Category> byId = categoriesById(pathIds);
        List<Category> path = pathIds.stream()
                .map(id -> {
                    Category c = byId.get(id);
                    if (c == null) {
                        throw new IllegalStateException(
                                "Category " + id + " on the path of " + category.id() + " does not exist");
                    }
                    return c;
                })
                .toList();
        return new ProductDetails(product, path);
    }

    private Map<UUID, Category> categoriesById(List<UUID> ids) {
        if (ids.isEmpty()) {
            return Map.of();
        }
        return categories.findAllById(ids).stream().collect(Collectors.toMap(Category::id, Function.identity()));
    }

    private static Category categoryOf(Product product, Map<UUID, Category> categoriesById) {
        Category category = categoriesById.get(product.categoryId());
        if (category == null) {
            throw new IllegalStateException(
                    "Category " + product.categoryId() + " of product " + product.id() + " does not exist");
        }
        return category;
    }

    private static Specification<Product> matching(ProductFilter filter, @Nullable List<UUID> categoryIds) {
        return (root, query, cb) -> {
            List<Predicate> predicates = new ArrayList<>();
            predicates.add(cb.equal(root.get("status"), ProductStatus.ACTIVE));
            if (categoryIds != null) {
                predicates.add(root.get("categoryId").in(categoryIds));
            }
            if (filter.minPrice() != null) {
                predicates.add(cb.greaterThanOrEqualTo(root.get("priceAmount"), filter.minPrice()));
            }
            if (filter.maxPrice() != null) {
                predicates.add(cb.lessThanOrEqualTo(root.get("priceAmount"), filter.maxPrice()));
            }
            return cb.and(predicates.toArray(Predicate[]::new));
        };
    }
}
