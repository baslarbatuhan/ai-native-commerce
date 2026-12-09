package com.ainativecommerce.commerce.catalog.web;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import com.ainativecommerce.commerce.catalog.internal.ProductSort;
import com.ainativecommerce.commerce.catalog.web.StrictParameterBinding.ProductSortEditor;
import com.ainativecommerce.commerce.catalog.web.StrictParameterBinding.UuidEditor;
import java.util.UUID;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;
import org.springframework.beans.TypeMismatchException;
import org.springframework.web.bind.WebDataBinder;

/** Request-parameter editors: contract values only, with no lenient fallback. */
class StrictParameterBindingTest {

    private final WebDataBinder binder = binder();

    @Test
    void acceptsPlainDecimalIntegersIncludingNegativeOnes() {
        assertThat(binder.convertIfNecessary("0", int.class)).isEqualTo(0);
        assertThat(binder.convertIfNecessary("100", int.class)).isEqualTo(100);
        assertThat(binder.convertIfNecessary("-1", int.class))
                .as("reaches @Min")
                .isEqualTo(-1);
        assertThat(binder.convertIfNecessary("2147483647", Integer.class)).isEqualTo(Integer.MAX_VALUE);
    }

    @ParameterizedTest
    @ValueSource(
            strings = {"", " ", "0x64", "#10", "+1", "1 0", " 1", "1 ", "1.5", "1e1", "01", "abc", "2147483648", "-"})
    void rejectsWhatSpringsDefaultNumberParsingWouldAccept(String value) {
        assertThatThrownBy(() -> binder.convertIfNecessary(value, int.class)).isInstanceOf(TypeMismatchException.class);
        assertThatThrownBy(() -> binder.convertIfNecessary(value, Integer.class))
                .isInstanceOf(TypeMismatchException.class);
    }

    @Test
    void springsDefaultNumberParsingIsLenient() {
        WebDataBinder plain = new WebDataBinder(null);

        assertThat(plain.convertIfNecessary("0x64", int.class)).isEqualTo(100);
        assertThat(plain.convertIfNecessary("#10", int.class)).isEqualTo(16);
    }

    @Test
    void acceptsCanonicalUuidsInEitherCase() {
        UUID expected = UUID.fromString("0193f0a1-4c2e-7b5d-9a10-3e5f7c9d1b2a");

        assertThat(binder.convertIfNecessary("0193f0a1-4c2e-7b5d-9a10-3e5f7c9d1b2a", UUID.class))
                .isEqualTo(expected);
        assertThat(binder.convertIfNecessary("0193F0A1-4C2E-7B5D-9A10-3E5F7C9D1B2A", UUID.class))
                .isEqualTo(expected);
    }

    @ParameterizedTest
    @ValueSource(strings = {"", " ", "123", "not-a-uuid", "1-2-3-4-5", "0193f0a1-4c2e-7b5d-9a10-3e5f7c9d1b2a0"})
    void rejectsAnythingElseAsAUuid(String value) {
        assertThatThrownBy(() -> binder.convertIfNecessary(value, UUID.class))
                .isInstanceOf(TypeMismatchException.class);
    }

    @Test
    void isStricterThanUuidFromString() {
        assertThat(UUID.fromString("1-2-3-4-5"))
                .as("UUID.fromString accepts short groups")
                .isNotNull();
        assertThatThrownBy(() -> new UuidEditor().setAsText("1-2-3-4-5")).isInstanceOf(IllegalArgumentException.class);
    }

    @Test
    void convertsContractSortValuesOnlyNotConstantNames() {
        assertThat(binder.convertIfNecessary("name_tr_asc", ProductSort.class)).isEqualTo(ProductSort.NAME_TR_ASC);
        assertThatThrownBy(() -> binder.convertIfNecessary("NAME_TR_ASC", ProductSort.class))
                .isInstanceOf(TypeMismatchException.class);
        assertThatThrownBy(() -> new ProductSortEditor().setAsText("name-tr-asc"))
                .isInstanceOf(IllegalArgumentException.class);
    }

    @Test
    void conversionFailureReasonsNameTheExpectedValues() {
        assertThat(RequestParameters.conversionFailure(ProductSort.class))
                .isEqualTo("must be one of newest, price_asc, price_desc, name_en_asc, name_tr_asc");
        assertThat(RequestParameters.conversionFailure(int.class)).isEqualTo("must be an integer");
        assertThat(RequestParameters.conversionFailure(UUID.class)).isEqualTo("must be a UUID");
    }

    private static WebDataBinder binder() {
        WebDataBinder binder = new WebDataBinder(null);
        new StrictParameterBinding().strictParameters(binder);
        return binder;
    }
}
