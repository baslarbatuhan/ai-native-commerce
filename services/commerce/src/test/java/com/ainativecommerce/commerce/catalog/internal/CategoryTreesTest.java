package com.ainativecommerce.commerce.catalog.internal;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import com.ainativecommerce.commerce.shared.LocalizedText;
import java.math.BigDecimal;
import java.time.Instant;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.Test;

/** Category tree building: sibling order, subtree counts and categories without products. */
class CategoryTreesTest {

    private static final Instant T0 = Instant.parse("2026-12-09T10:00:00Z");

    private final Category home = category("home", null, 1);
    private final Category fashion = category("fashion", null, 0);
    private final Category cookware = category("home/cookware", home, 0);
    private final Category pans = category("home/cookware/pans", cookware, 0);
    private final Category decor = category("home/decor", home, 0); // same position as cookware: key decides
    private final Category shoes = category("fashion/shoes", fashion, 0);

    @Test
    void ordersSiblingsByPositionThenKeyAndCountsWholeSubtrees() {
        List<CategoryTreeNode> roots = CategoryTrees.build(
                List.of(pans, decor, shoes, home, cookware, fashion),
                Map.of(pans.id(), 2L, cookware.id(), 1L, home.id(), 4L, decor.id(), 3L));

        assertThat(roots).extracting(n -> n.category().key()).containsExactly("fashion", "home");
        CategoryTreeNode fashionNode = roots.get(0);
        CategoryTreeNode homeNode = roots.get(1);
        assertThat(fashionNode.productCount()).isZero();
        assertThat(fashionNode.children()).singleElement().satisfies(n -> {
            assertThat(n.category()).isSameAs(shoes);
            assertThat(n.productCount()).isZero();
            assertThat(n.children()).isEmpty();
        });
        assertThat(homeNode.productCount()).isEqualTo(10); // 4 direct + cookware 1 + pans 2 + decor 3
        assertThat(homeNode.children())
                .extracting(n -> n.category().key(), CategoryTreeNode::productCount)
                .containsExactly(
                        org.assertj.core.groups.Tuple.tuple("home/cookware", 3),
                        org.assertj.core.groups.Tuple.tuple("home/decor", 3));
        assertThat(homeNode.children().getFirst().children())
                .singleElement()
                .extracting(CategoryTreeNode::productCount)
                .isEqualTo(2);
    }

    @Test
    void ignoresCountsOfUnknownCategoriesAndBuildsAnEmptyTree() {
        assertThat(CategoryTrees.build(List.of(), Map.of(home.id(), 1L))).isEmpty();
    }

    @Test
    void productFilterRejectsAnInvertedPriceRange() {
        assertThat(new ProductFilter(null, BigDecimal.ONE, BigDecimal.ONE).minPrice())
                .isEqualTo(BigDecimal.ONE);
        assertThatThrownBy(() -> new ProductFilter(null, BigDecimal.TEN, BigDecimal.ONE))
                .isInstanceOf(IllegalArgumentException.class);
    }

    private static Category category(String key, Category parent, int position) {
        String leaf = key.substring(key.lastIndexOf('/') + 1);
        return Category.create(key, parent, position, LocalizedText.of(leaf + " en", leaf + " tr"), T0);
    }
}
