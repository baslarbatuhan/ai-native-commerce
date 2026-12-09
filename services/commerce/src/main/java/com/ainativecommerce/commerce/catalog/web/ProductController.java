package com.ainativecommerce.commerce.catalog.web;

import com.ainativecommerce.commerce.catalog.internal.CatalogQueries;
import com.ainativecommerce.commerce.catalog.internal.ProductFilter;
import com.ainativecommerce.commerce.catalog.internal.ProductListItem;
import com.ainativecommerce.commerce.catalog.internal.ProductSort;
import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Size;
import java.math.BigDecimal;
import java.util.List;
import java.util.UUID;
import org.jspecify.annotations.Nullable;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.data.domain.Page;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

/**
 * Products of the public catalog read API ({@code listProducts}, {@code getProduct}, {@code getProductBySlug} in
 * {@code contracts/commerce.yaml}). Parameter constraints mirror the contract; Spring MVC's method validation turns
 * violations into a validation-error problem ({@link ProblemDetailsAdvice}). Do not annotate this class with
 * {@code @Validated}: that would switch to AOP validation and {@code ConstraintViolationException}.
 */
@RestController
@RequestMapping("/api/v1/products")
class ProductController {

    /** {@code DecimalAmountInput}: a non-negative amount with up to two fraction digits. */
    static final String DECIMAL_AMOUNT_INPUT = "^(0|[1-9][0-9]{0,9})(\\.[0-9]{1,2})?$";

    static final String DECIMAL_AMOUNT_REASON = "must be a non-negative decimal amount with up to two fraction digits";

    // Reasons are English literals (contract: InvalidParam.reason is English). Bean Validation's default messages are
    // localized to the request/JVM locale, which is Turkish on the dev machine. {value} is still interpolated.
    static final String MIN_REASON = "must be greater than or equal to {value}";
    static final String MAX_REASON = "must be less than or equal to {value}";

    /** {@code Slug}: lowercase ASCII letters, digits and single hyphens. */
    static final String SLUG = "^[a-z0-9]+(?:-[a-z0-9]+)*$";

    private static final Logger log = LoggerFactory.getLogger(ProductController.class);

    private final CatalogQueries queries;

    ProductController(CatalogQueries queries) {
        this.queries = queries;
    }

    @GetMapping
    ProductPageResponse listProducts(
            @RequestParam(name = "categoryId", required = false) @Nullable UUID categoryId,
            @RequestParam(name = "minPrice", required = false)
                    @Pattern(regexp = DECIMAL_AMOUNT_INPUT, message = DECIMAL_AMOUNT_REASON)
                    @Nullable
                    String minPrice,
            @RequestParam(name = "maxPrice", required = false)
                    @Pattern(regexp = DECIMAL_AMOUNT_INPUT, message = DECIMAL_AMOUNT_REASON)
                    @Nullable
                    String maxPrice,
            @RequestParam(name = "page", defaultValue = "0")
                    @Min(value = 0, message = MIN_REASON)
                    @Max(value = 10000, message = MAX_REASON)
                    int page,
            @RequestParam(name = "size", defaultValue = "24")
                    @Min(value = 1, message = MIN_REASON)
                    @Max(value = CatalogQueries.MAX_PAGE_SIZE, message = MAX_REASON)
                    int size,
            @RequestParam(name = "sort", defaultValue = "newest") ProductSort sort) {
        BigDecimal min = minPrice == null ? null : new BigDecimal(minPrice);
        BigDecimal max = maxPrice == null ? null : new BigDecimal(maxPrice);
        if (min != null && max != null && min.compareTo(max) > 0) {
            throw new InvalidParametersException(
                    List.of(InvalidParam.query("minPrice", "must not be greater than maxPrice")));
        }
        Page<ProductListItem> result = queries.listProducts(new ProductFilter(categoryId, min, max), sort, page, size);
        log.atDebug()
                .addKeyValue("categoryId", categoryId)
                .addKeyValue("minPrice", minPrice)
                .addKeyValue("maxPrice", maxPrice)
                .addKeyValue("sort", sort.parameterValue())
                .addKeyValue("page", page)
                .addKeyValue("size", size)
                .addKeyValue("totalElements", result.getTotalElements())
                .log("Listed {} of {} products", result.getNumberOfElements(), result.getTotalElements());
        return ProductPageResponse.of(result);
    }

    @GetMapping("/{productId}")
    ProductDetailResponse getProduct(@PathVariable("productId") UUID productId) {
        return queries.findProduct(productId)
                .map(ProductDetailResponse::of)
                .orElseThrow(() -> ProductNotFoundException.byId(productId));
    }

    @GetMapping("/by-slug/{slug}")
    ProductDetailResponse getProductBySlug(
            @PathVariable("slug")
                    @Pattern(
                            regexp = SLUG,
                            message = "must be lowercase ASCII letters and digits separated by single hyphens")
                    @Size(max = 128, message = "must be at most {max} characters long")
                    String slug) {
        return queries.findProductBySlug(slug)
                .map(ProductDetailResponse::of)
                .orElseThrow(() -> ProductNotFoundException.bySlug(slug));
    }
}
