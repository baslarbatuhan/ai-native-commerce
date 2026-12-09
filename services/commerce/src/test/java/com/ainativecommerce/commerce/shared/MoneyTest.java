package com.ainativecommerce.commerce.shared;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import java.math.BigDecimal;
import java.util.Currency;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;
import tools.jackson.databind.DatabindException;
import tools.jackson.databind.json.JsonMapper;

class MoneyTest {

    /** The contract's DecimalAmount pattern (contracts/commerce.yaml, the event and import schemas). */
    private static final String AMOUNT_PATTERN = "^(0|[1-9][0-9]{0,9})\\.[0-9]{2}$";

    private static final Currency TRY = Currency.getInstance("TRY");

    private final JsonMapper json = JsonMapper.builder().build();

    @Test
    void normalizesTheScaleToTheCurrencysFractionDigits() {
        Money money = Money.of("1299.9", "TRY");
        assertThat(money.amount()).isEqualByComparingTo("1299.90");
        assertThat(money.amount().scale()).isEqualTo(2);
        assertThat(Money.of("1500", "TRY").amountString()).isEqualTo("1500.00");
        assertThat(Money.of("0", "TRY").amountString()).isEqualTo("0.00");
    }

    @Test
    void rejectsMoreFractionDigitsThanTheCurrencyAllows() {
        assertThatThrownBy(() -> Money.of("1.234", "TRY")).isInstanceOf(IllegalArgumentException.class);
    }

    @Test
    void acceptsTrailingZerosBeyondTheScale() {
        assertThat(Money.of("12.3400", "TRY").amountString()).isEqualTo("12.34");
    }

    @Test
    void roundsOnlyWhenAskedToWithHalfEven() {
        assertThat(Money.rounded(new BigDecimal("2.345"), TRY).amountString()).isEqualTo("2.34");
        assertThat(Money.rounded(new BigDecimal("2.355"), TRY).amountString()).isEqualTo("2.36");
    }

    @Test
    void neverWritesAnExponent() {
        assertThat(new Money(new BigDecimal("1E+3"), TRY).amountString()).isEqualTo("1000.00");
    }

    @Test
    void valuesWithTheSameAmountAreEqualRegardlessOfInputScale() {
        assertThat(Money.of("10", "TRY")).isEqualTo(Money.of("10.00", "TRY"));
    }

    @ParameterizedTest
    @ValueSource(strings = {"0", "0.5", "1299.9", "1299.90", "9999999999.99"})
    void serializedAmountMatchesTheContractPattern(String amount) {
        String serialized = json.writeValueAsString(Money.of(amount, "TRY"));
        String written = json.readTree(serialized).get("amount").asString();

        assertThat(written).matches(AMOUNT_PATTERN);
        assertThat(json.readTree(serialized).get("currency").asString()).isEqualTo("TRY");
    }

    @Test
    void serializesAmountAsAString() {
        assertThat(json.writeValueAsString(Money.of("1299.90", "TRY")))
                .isEqualTo("{\"amount\":\"1299.90\",\"currency\":\"TRY\"}");
    }

    @Test
    void roundTripsThroughJson() {
        Money money = Money.of("849.50", "TRY");
        assertThat(json.readValue(json.writeValueAsString(money), Money.class)).isEqualTo(money);
    }

    @Test
    void rejectsANumericAmountInJson() {
        assertThatThrownBy(() -> json.readValue("{\"amount\":1299.9,\"currency\":\"TRY\"}", Money.class))
                .isInstanceOf(DatabindException.class);
    }

    @Test
    void rejectsAnInvalidAmountInJson() {
        assertThatThrownBy(() -> json.readValue("{\"amount\":\"1.999\",\"currency\":\"TRY\"}", Money.class))
                .isInstanceOf(DatabindException.class);
    }
}
