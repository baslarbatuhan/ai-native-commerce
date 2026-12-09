package com.ainativecommerce.commerce.catalog.internal;

import java.util.Arrays;
import java.util.List;
import java.util.Optional;
import org.springframework.data.domain.Sort;

/**
 * The product list sorts of the contract ({@code ProductSort} in {@code contracts/commerce.yaml}). Every sort ends
 * with a product-id tie-break, so paging is stable; the tie-break direction matches the indexes
 * {@code (price_amount, id)} and {@code (created_at DESC, id DESC)}. The name sorts use the columns' ICU collations
 * ({@code en-x-icu}, {@code tr-x-icu}).
 */
public enum ProductSort {
    NEWEST("newest", Sort.by(Sort.Order.desc("createdAt"), Sort.Order.desc("id"))),
    PRICE_ASC("price_asc", Sort.by(Sort.Order.asc("priceAmount"), Sort.Order.asc("id"))),
    PRICE_DESC("price_desc", Sort.by(Sort.Order.desc("priceAmount"), Sort.Order.desc("id"))),
    NAME_EN_ASC("name_en_asc", Sort.by(Sort.Order.asc("nameEn"), Sort.Order.asc("id"))),
    NAME_TR_ASC("name_tr_asc", Sort.by(Sort.Order.asc("nameTr"), Sort.Order.asc("id")));

    private final String parameterValue;
    private final Sort sort;

    ProductSort(String parameterValue, Sort sort) {
        this.parameterValue = parameterValue;
        this.sort = sort;
    }

    /** The value of the {@code sort} query parameter, e.g. {@code price_asc}. */
    public String parameterValue() {
        return parameterValue;
    }

    Sort sort() {
        return sort;
    }

    /** The sort for a {@code sort} query parameter value (exact, case-sensitive match). */
    public static Optional<ProductSort> fromParameterValue(String value) {
        return Arrays.stream(values())
                .filter(s -> s.parameterValue.equals(value))
                .findFirst();
    }

    /** Every accepted {@code sort} parameter value, in contract order. */
    public static List<String> parameterValues() {
        return Arrays.stream(values()).map(ProductSort::parameterValue).toList();
    }
}
