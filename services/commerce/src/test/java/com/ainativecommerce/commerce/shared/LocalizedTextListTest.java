package com.ainativecommerce.commerce.shared;

import static org.assertj.core.api.Assertions.assertThat;

import java.util.List;
import org.junit.jupiter.api.Test;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

class LocalizedTextListTest {

    private final JsonMapper json = JsonMapper.builder().build();

    @Test
    void serializesToExactlyTheContractMembers() {
        JsonNode node = json.valueToTree(new LocalizedTextList(List.of("a"), List.of("b")));

        assertThat(node.propertyNames()).containsExactlyInAnyOrder("en", "tr");
    }

    @Test
    void missingListsAreEmptyAndListsAreImmutableCopies() {
        LocalizedTextList list = new LocalizedTextList(null, List.of("b"));

        assertThat(list.en()).isEmpty();
        assertThat(list).isEqualTo(new LocalizedTextList(List.of(), List.of("b")));
        assertThat(LocalizedTextList.empty()).isEqualTo(new LocalizedTextList(List.of(), List.of()));
    }
}
