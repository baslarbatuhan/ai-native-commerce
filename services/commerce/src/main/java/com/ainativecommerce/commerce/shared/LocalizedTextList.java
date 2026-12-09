package com.ainativecommerce.commerce.shared;

import java.util.List;

/**
 * An ordered list of short texts (e.g. bullet points) in both content locales (ADR-0005). Lists may be empty and
 * are immutable. Serialized as exactly {@code {"en": [...], "tr": [...]}}: do not add {@code isX()}/{@code getX()}
 * methods, which Jackson would serialize as extra members (the import schema forbids them).
 */
public record LocalizedTextList(List<String> en, List<String> tr) {

    private static final LocalizedTextList EMPTY = new LocalizedTextList(List.of(), List.of());

    public LocalizedTextList {
        en = en == null ? List.of() : List.copyOf(en);
        tr = tr == null ? List.of() : List.copyOf(tr);
    }

    public static LocalizedTextList empty() {
        return EMPTY;
    }
}
