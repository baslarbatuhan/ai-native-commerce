package com.ainativecommerce.commerce.catalog.web;

import com.ainativecommerce.commerce.catalog.internal.CategoryTreeNode;
import com.ainativecommerce.commerce.shared.LocalizedText;
import java.util.List;
import java.util.UUID;

/** {@code CategoryTree} of {@code contracts/commerce.yaml}. */
record CategoryTreeResponse(List<Node> categories) {

    /** {@code CategoryNode}: a {@code CategoryRef} with its subtree product count and children. */
    record Node(UUID id, LocalizedText slug, LocalizedText name, int productCount, List<Node> children) {

        static Node of(CategoryTreeNode node) {
            return new Node(
                    node.category().id(),
                    node.category().slug(),
                    node.category().name(),
                    node.productCount(),
                    node.children().stream().map(Node::of).toList());
        }
    }

    static CategoryTreeResponse of(List<CategoryTreeNode> roots) {
        return new CategoryTreeResponse(roots.stream().map(Node::of).toList());
    }
}
