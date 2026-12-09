package com.ainativecommerce.commerce.shared;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.util.Currency;
import java.util.Objects;
import tools.jackson.core.JsonGenerator;
import tools.jackson.core.JsonParser;
import tools.jackson.databind.DeserializationContext;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.SerializationContext;
import tools.jackson.databind.annotation.JsonDeserialize;
import tools.jackson.databind.annotation.JsonSerialize;
import tools.jackson.databind.deser.std.StdDeserializer;
import tools.jackson.databind.ser.std.StdSerializer;

/**
 * An exact monetary amount (ADR-0006). The amount always carries the currency's default number of fraction digits
 * (2 for TRY and USD). Construction never rounds silently: an amount with more fraction digits than the currency
 * allows is rejected, and rounding happens only through {@link #rounded(BigDecimal, Currency)}.
 *
 * <p>JSON shape: {@code {"amount": "1299.90", "currency": "TRY"}}, the amount being a plain decimal string.
 */
@JsonSerialize(using = Money.Serializer.class)
@JsonDeserialize(using = Money.Deserializer.class)
public record Money(BigDecimal amount, Currency currency) {

    public Money {
        Objects.requireNonNull(amount, "amount");
        Objects.requireNonNull(currency, "currency");
        int digits = fractionDigits(currency);
        if (amount.stripTrailingZeros().scale() > digits) {
            throw new IllegalArgumentException("Amount " + amount.toPlainString() + " has more than " + digits
                    + " fraction digits for " + currency);
        }
        amount = amount.setScale(digits, RoundingMode.UNNECESSARY);
    }

    /** Parses a decimal string and an ISO 4217 code, e.g. {@code Money.of("1299.90", "TRY")}. */
    public static Money of(String amount, String currencyCode) {
        Objects.requireNonNull(amount, "amount");
        Objects.requireNonNull(currencyCode, "currencyCode");
        return new Money(new BigDecimal(amount), Currency.getInstance(currencyCode));
    }

    /** Rounds {@code amount} to the currency's fraction digits with {@link RoundingMode#HALF_EVEN}. */
    public static Money rounded(BigDecimal amount, Currency currency) {
        return new Money(amount.setScale(fractionDigits(currency), RoundingMode.HALF_EVEN), currency);
    }

    /** The amount as a plain decimal string with exactly the currency's fraction digits (never an exponent). */
    public String amountString() {
        return amount.toPlainString();
    }

    public String currencyCode() {
        return currency.getCurrencyCode();
    }

    private static int fractionDigits(Currency currency) {
        int digits = currency.getDefaultFractionDigits();
        return Math.max(digits, 0);
    }

    /** Jackson 3 serializer: writes the amount as a string so clients never see binary floating point. */
    public static final class Serializer extends StdSerializer<Money> {

        public Serializer() {
            super(Money.class);
        }

        @Override
        public void serialize(Money value, JsonGenerator gen, SerializationContext ctxt) {
            gen.writeStartObject();
            gen.writeStringProperty("amount", value.amountString());
            gen.writeStringProperty("currency", value.currencyCode());
            gen.writeEndObject();
        }
    }

    /** Jackson 3 deserializer for {@code {"amount": "<decimal string>", "currency": "<ISO 4217>"}}. */
    public static final class Deserializer extends StdDeserializer<Money> {

        public Deserializer() {
            super(Money.class);
        }

        @Override
        public Money deserialize(JsonParser p, DeserializationContext ctxt) {
            JsonNode node = ctxt.readTree(p);
            JsonNode amount = node.get("amount");
            JsonNode currency = node.get("currency");
            if (amount == null || !amount.isString() || currency == null || !currency.isString()) {
                return ctxt.reportInputMismatch(Money.class, "Money needs string members 'amount' and 'currency'");
            }
            try {
                return Money.of(amount.asString(), currency.asString());
            } catch (IllegalArgumentException | ArithmeticException e) {
                return ctxt.reportInputMismatch(Money.class, "Invalid money: %s", e.getMessage());
            }
        }
    }
}
