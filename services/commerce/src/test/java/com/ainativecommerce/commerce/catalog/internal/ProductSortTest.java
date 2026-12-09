package com.ainativecommerce.commerce.catalog.internal;

import static org.assertj.core.api.Assertions.assertThat;

import org.junit.jupiter.api.Test;
import org.springframework.data.domain.Sort;
import tools.jackson.databind.JsonNode;

/** The sorts match the contract's {@code ProductSort} enum and its tie-break rules. */
class ProductSortTest {

    @Test
    void parameterValuesAreExactlyTheContractEnum() {
        JsonNode values = ContractValidation.commerceApi().node("/components/schemas/ProductSort/enum");

        assertThat(ProductSort.parameterValues())
                .containsExactlyElementsOf(
                        values.values().stream().map(JsonNode::asString).toList());
        assertThat(ContractValidation.commerceApi()
                        .node("/components/schemas/ProductSort/default")
                        .asString())
                .isEqualTo(ProductSort.NEWEST.parameterValue());
    }

    @Test
    void parsesExactValuesOnly() {
        assertThat(ProductSort.fromParameterValue("price_desc")).contains(ProductSort.PRICE_DESC);
        assertThat(ProductSort.fromParameterValue("PRICE_DESC")).isEmpty();
        assertThat(ProductSort.fromParameterValue("price-desc")).isEmpty();
    }

    @Test
    void tieBreaksOnIdDescendingForNewestAndPriceDescAscendingOtherwise() {
        assertThat(ProductSort.NEWEST.sort()).containsExactly(Sort.Order.desc("createdAt"), Sort.Order.desc("id"));
        assertThat(ProductSort.PRICE_ASC.sort()).containsExactly(Sort.Order.asc("priceAmount"), Sort.Order.asc("id"));
        assertThat(ProductSort.PRICE_DESC.sort())
                .containsExactly(Sort.Order.desc("priceAmount"), Sort.Order.desc("id"));
        assertThat(ProductSort.NAME_EN_ASC.sort()).containsExactly(Sort.Order.asc("nameEn"), Sort.Order.asc("id"));
        assertThat(ProductSort.NAME_TR_ASC.sort()).containsExactly(Sort.Order.asc("nameTr"), Sort.Order.asc("id"));
    }
}
