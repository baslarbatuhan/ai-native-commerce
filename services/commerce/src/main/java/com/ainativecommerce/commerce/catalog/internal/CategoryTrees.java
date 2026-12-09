package com.ainativecommerce.commerce.catalog.internal;

import java.util.ArrayList;
import java.util.Comparator;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import org.jspecify.annotations.Nullable;

/** Builds the category tree with subtree product counts from flat rows (pure function, no database access). */
final class CategoryTrees {

    private static final Comparator<Category> SIBLING_ORDER =
            Comparator.comparingInt(Category::position).thenComparing(Category::key);

    private CategoryTrees() {}

    /**
     * @param categories every category
     * @param directCounts active products per category id, direct members only (missing means 0)
     * @return the root categories ordered by position (then key), each with its subtree
     */
    static List<CategoryTreeNode> build(List<Category> categories, Map<UUID, Long> directCounts) {
        Map<UUID, Long> subtreeCounts = new HashMap<>();
        Map<UUID, Category> byId = new HashMap<>();
        Map<@Nullable UUID, List<Category>> childrenByParent = new HashMap<>();
        for (Category category : categories) {
            byId.put(category.id(), category);
            childrenByParent
                    .computeIfAbsent(category.parentId(), k -> new ArrayList<>())
                    .add(category);
        }
        directCounts.forEach((categoryId, count) -> {
            Category category = byId.get(categoryId);
            if (category != null) {
                // path runs from the root to the category itself, so every ancestor and the category get the count
                category.path().forEach(id -> subtreeCounts.merge(id, count, Long::sum));
            }
        });
        return nodes(null, childrenByParent, subtreeCounts);
    }

    private static List<CategoryTreeNode> nodes(
            @Nullable UUID parentId,
            Map<@Nullable UUID, List<Category>> childrenByParent,
            Map<UUID, Long> subtreeCounts) {
        return childrenByParent.getOrDefault(parentId, List.of()).stream()
                .sorted(SIBLING_ORDER)
                .map(category -> new CategoryTreeNode(
                        category,
                        Math.toIntExact(subtreeCounts.getOrDefault(category.id(), 0L)),
                        nodes(category.id(), childrenByParent, subtreeCounts)))
                .toList();
    }
}
