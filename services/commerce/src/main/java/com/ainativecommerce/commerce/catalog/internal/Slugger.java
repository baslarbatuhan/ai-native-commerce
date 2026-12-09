package com.ainativecommerce.commerce.catalog.internal;

import java.text.Normalizer;
import java.util.Locale;
import java.util.regex.Pattern;

/**
 * URL slugs for catalog content (ADR-0005).
 *
 * <ul>
 *   <li>{@link #slugify}: Turkish transliteration first, then NFD with combining marks removed, {@code Locale.ROOT}
 *       lowercase (never a Turkish locale, where {@code I} becomes a dotless {@code ı}), runs of other characters
 *       collapsed to one hyphen, and leading/trailing hyphens trimmed.
 *   <li>{@link #productSlug}: {@code slugify(name)} cut at a word boundary at {@value #MAX_NAME_PART} characters,
 *       plus {@code "-" + lower(sku)}; just {@code lower(sku)} when the name has no slug characters. The name part
 *       never ends in a hyphen and SKUs contain none, so the segment after the last hyphen is exactly the SKU and
 *       product slugs are unique by construction.
 *   <li>{@link #categorySlug}: {@code slugify(name)} with the same cut and no suffix; uniqueness is checked by the
 *       importer.
 * </ul>
 *
 * <p>The seed validator has a Python port in {@code data/src/anc_data/slugs.py}: change both together and copy new
 * golden cases from {@code SluggerTest} into {@code data/tests/test_slugs.py}.
 */
public final class Slugger {

    static final int MAX_NAME_PART = 80;

    private static final Pattern COMBINING_MARKS = Pattern.compile("\\p{M}+");
    private static final Pattern NON_ALPHANUMERIC = Pattern.compile("[^a-z0-9]+");

    private Slugger() {}

    public static String slugify(String text) {
        String transliterated = transliterateTurkish(text);
        String decomposed = Normalizer.normalize(transliterated, Normalizer.Form.NFD);
        String withoutMarks = COMBINING_MARKS.matcher(decomposed).replaceAll("");
        String lower = withoutMarks.toLowerCase(Locale.ROOT);
        String hyphenated = NON_ALPHANUMERIC.matcher(lower).replaceAll("-");
        return trimHyphens(hyphenated);
    }

    public static String productSlug(String name, String sku) {
        String suffix = sku.toLowerCase(Locale.ROOT);
        String namePart = cut(slugify(name));
        return namePart.isEmpty() ? suffix : namePart + "-" + suffix;
    }

    /** The category slug, or an empty string when the name has no slug characters (the importer rejects that). */
    public static String categorySlug(String name) {
        return cut(slugify(name));
    }

    /** Cuts a slug to at most {@value #MAX_NAME_PART} characters, at the last hyphen if the cut splits a word. */
    static String cut(String slug) {
        if (slug.length() <= MAX_NAME_PART) {
            return slug;
        }
        if (slug.charAt(MAX_NAME_PART) == '-') {
            return trimHyphens(slug.substring(0, MAX_NAME_PART));
        }
        String head = slug.substring(0, MAX_NAME_PART);
        int lastHyphen = head.lastIndexOf('-');
        return trimHyphens(lastHyphen > 0 ? head.substring(0, lastHyphen) : head);
    }

    private static String transliterateTurkish(String text) {
        StringBuilder out = new StringBuilder(text.length());
        for (int i = 0; i < text.length(); i++) {
            char c = text.charAt(i);
            out.append(
                    switch (c) {
                        case 'ç', 'Ç' -> 'c';
                        case 'ğ', 'Ğ' -> 'g';
                        case 'ı', 'İ' -> 'i';
                        case 'ö', 'Ö' -> 'o';
                        case 'ş', 'Ş' -> 's';
                        case 'ü', 'Ü' -> 'u';
                        default -> c;
                    });
        }
        return out.toString();
    }

    private static String trimHyphens(String s) {
        int start = 0;
        int end = s.length();
        while (start < end && s.charAt(start) == '-') {
            start++;
        }
        while (end > start && s.charAt(end - 1) == '-') {
            end--;
        }
        return s.substring(start, end);
    }
}
