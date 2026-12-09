package com.ainativecommerce.commerce.catalog.internal;

import static org.assertj.core.api.Assertions.assertThat;

import java.util.regex.Pattern;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;

class SluggerTest {

    private static final Pattern SLUG = Pattern.compile("^[a-z0-9]+(?:-[a-z0-9]+)*$");

    @ParameterizedTest(name = "[{index}] \"{0}\" -> {1}")
    @CsvSource(
            delimiter = '|',
            value = {
                "İstanbul                  | istanbul",
                "ISPARTA                   | isparta",
                "ılık ırmak                | ilik-irmak",
                "Işık                      | isik",
                "Şişe ve Şeker             | sise-ve-seker",
                "Yağmurluk Ğ               | yagmurluk-g",
                "Çocuk Ürünleri Öğretici   | cocuk-urunleri-ogretici",
                "Ev ve Mutfak              | ev-ve-mutfak",
                "Pişirme Gereçleri         | pisirme-gerecleri",
                "Café Crème                | cafe-creme",
            })
    void transliteratesTurkishAndStripsDiacritics(String input, String expected) {
        assertThat(Slugger.slugify(input)).isEqualTo(expected);
    }

    @Test
    void neverLowercasesWithATurkishLocale() {
        // With Locale("tr"), "I".toLowerCase() is the dotless "ı", which would then be dropped as non-ASCII.
        assertThat(Slugger.slugify("IKEA ID")).isEqualTo("ikea-id");
    }

    @Test
    void collapsesPunctuationAndWhitespaceIntoSingleHyphens() {
        assertThat(Slugger.slugify("Kuzina Non-Stick Frying Pan, 28 cm"))
                .isEqualTo("kuzina-non-stick-frying-pan-28-cm");
        assertThat(Slugger.slugify("Home & Kitchen")).isEqualTo("home-kitchen");
        assertThat(Slugger.slugify("a -- b __ c / d")).isEqualTo("a-b-c-d");
    }

    @Test
    void trimsLeadingAndTrailingHyphens() {
        assertThat(Slugger.slugify("  --(Special Edition)!! ")).isEqualTo("special-edition");
        assertThat(Slugger.slugify("-x-")).isEqualTo("x");
    }

    @Test
    void productSlugEndsWithTheLowercasedSku() {
        assertThat(Slugger.productSlug("Kuzina Non-Stick Frying Pan, 28 cm", "B07KXQ9RZ4"))
                .isEqualTo("kuzina-non-stick-frying-pan-28-cm-b07kxq9rz4");
        assertThat(Slugger.productSlug("Kuzina Yapışmaz Kızartma Tavası, 28 cm", "B07KXQ9RZ4"))
                .isEqualTo("kuzina-yapismaz-kizartma-tavasi-28-cm-b07kxq9rz4");
    }

    @Test
    void nameWithoutSlugCharactersYieldsTheSkuAlone() {
        assertThat(Slugger.productSlug("™ — !!!", "ABC123")).isEqualTo("abc123");
        assertThat(Slugger.productSlug("日本語", "ABC123")).isEqualTo("abc123");
        assertThat(Slugger.categorySlug("—")).isEmpty();
    }

    @Test
    void cutsTheNamePartAtAWordBoundaryAt80Characters() {
        String name = "word ".repeat(30); // "word-word-..." = 149 characters
        String slug = Slugger.productSlug(name, "SKU1");

        String namePart = slug.substring(0, slug.length() - "-sku1".length());
        assertThat(namePart.length()).isLessThanOrEqualTo(Slugger.MAX_NAME_PART);
        assertThat(namePart).endsWith("word").doesNotEndWith("-");
        assertThat(namePart.split("-")).allMatch("word"::equals);
        assertThat(slug).endsWith("-sku1").matches(SLUG);
    }

    @Test
    void cutsExactlyAtTheLimitWhenTheNextCharacterIsAHyphen() {
        String eighty = "a".repeat(39) + "-" + "b".repeat(40); // 80 characters
        assertThat(Slugger.cut(eighty + "-tail")).isEqualTo(eighty);
    }

    @Test
    void hardCutsASingleWordLongerThanTheLimit() {
        assertThat(Slugger.cut("x".repeat(100))).hasSize(80);
    }

    @Test
    void longestProductSlugFitsTheContractLimit() {
        String slug = Slugger.productSlug("y".repeat(200), "Z".repeat(40));
        assertThat(slug).hasSizeLessThanOrEqualTo(128).matches(SLUG);
    }

    @Test
    void segmentAfterTheLastHyphenIsAlwaysTheSku() {
        String slug = Slugger.productSlug("Foo Bar", "BAZ1");
        assertThat(slug.substring(slug.lastIndexOf('-') + 1)).isEqualTo("baz1");
    }
}
