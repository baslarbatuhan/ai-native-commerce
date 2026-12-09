package com.ainativecommerce.commerce.shared;

import static org.assertj.core.api.Assertions.assertThat;

import java.time.Clock;
import java.time.Instant;
import java.time.ZoneOffset;
import java.util.UUID;
import org.junit.jupiter.api.Test;

class UuidV7Test {

    @Test
    void hasVersion7AndTheRfcVariant() {
        UUID uuid = UuidV7.generate();
        assertThat(uuid.version()).isEqualTo(7);
        assertThat(uuid.variant()).isEqualTo(2);
    }

    @Test
    void startsWithTheUnixMillisecondTimestamp() {
        Instant instant = Instant.parse("2026-12-09T10:15:30.123Z");
        UUID uuid = UuidV7.generate(Clock.fixed(instant, ZoneOffset.UTC));
        assertThat(uuid.getMostSignificantBits() >>> 16).isEqualTo(instant.toEpochMilli());
    }

    @Test
    void laterTimestampsSortLater() {
        UUID earlier = UuidV7.generate(Clock.fixed(Instant.parse("2026-12-09T10:00:00Z"), ZoneOffset.UTC));
        UUID later = UuidV7.generate(Clock.fixed(Instant.parse("2026-12-09T10:00:01Z"), ZoneOffset.UTC));
        assertThat(later.toString()).isGreaterThan(earlier.toString());
    }
}
