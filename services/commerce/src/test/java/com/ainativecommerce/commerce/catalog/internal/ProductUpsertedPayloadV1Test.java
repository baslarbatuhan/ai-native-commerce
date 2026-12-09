package com.ainativecommerce.commerce.catalog.internal;

import static com.ainativecommerce.commerce.catalog.internal.TestProducts.fullProduct;
import static com.ainativecommerce.commerce.catalog.internal.TestProducts.minimalProduct;
import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import com.ainativecommerce.commerce.shared.LocalizedText;
import java.lang.reflect.Field;
import java.time.Instant;
import java.util.List;
import org.junit.jupiter.api.Test;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/** Payload mapping: the outbox payload validates against contracts/events/catalog.product.upserted.v1.schema.json. */
class ProductUpsertedPayloadV1Test {

    private static final ContractSchema SCHEMA = ContractSchema.load(ContractSchema.PRODUCT_UPSERTED_V1);
    private static final Instant T0 = Instant.parse("2026-12-09T10:15:30.123456Z");

    private final JsonMapper json = JsonMapper.builder().build();

    private final Category root =
            Category.create("home-kitchen", null, 0, LocalizedText.of("Home & Kitchen", "Ev ve Mutfak"), T0);
    private final Category leaf =
            Category.create("home-kitchen/cookware", root, 0, LocalizedText.of("Cookware", "Pişirme Gereçleri"), T0);

    @Test
    void fullProductPayloadIsValidAgainstTheSchema() throws Exception {
        Product product =
                persisted(Product.create(ProductContent.from(fullProduct("B07KXQ9RZ4", leaf.key()), leaf.id()), T0), 3);

        JsonNode payload = json.valueToTree(ProductUpsertedPayloadV1.of(product, leaf));

        assertThat(SCHEMA.validate(payload)).isEmpty();
        assertThat(payload.get("productId").asString()).isEqualTo(product.id().toString());
        assertThat(payload.get("version").asLong()).isEqualTo(3);
        assertThat(payload.get("categoryId").asString()).isEqualTo(leaf.id().toString());
        assertThat(payload.get("categoryPath").values())
                .extracting(JsonNode::asString)
                .containsExactly(root.id().toString(), leaf.id().toString());
        assertThat(payload.get("price").get("amount").asString()).isEqualTo("1299.90");
        assertThat(payload.get("slug").get("tr").asString())
                .isEqualTo("kuzina-yapismaz-kizartma-tavasi-28-cm-b07kxq9rz4");
        assertThat(payload.get("attributes").get("material").get("tr").asString())
                .isEqualTo("Alüminyum");
        assertThat(payload.get("images").get(1).has("width")).isFalse();
        assertThat(payload.get("createdAt").asString()).isEqualTo("2026-12-09T10:15:30.123456Z");
    }

    @Test
    void optionalMembersAreOmittedNotNull() throws Exception {
        Product product =
                persisted(Product.create(ProductContent.from(minimalProduct("ABC123", leaf.key()), leaf.id()), T0), 0);

        JsonNode payload = json.valueToTree(ProductUpsertedPayloadV1.of(product, leaf));

        assertThat(SCHEMA.validate(payload)).isEmpty();
        assertThat(payload.has("description")).isFalse();
        assertThat(payload.has("brand")).isFalse();
        assertThat(payload.get("status").asString()).isEqualTo("ACTIVE");
        assertThat(payload.get("highlights").get("en").isEmpty()).isTrue();
        assertThat(payload.get("attributes").isEmpty()).isTrue();
        assertThat(payload.get("images").isEmpty()).isTrue();
        assertThat(payload.get("stockQuantity").asInt()).isZero();
    }

    @Test
    void theSchemaRejectsAnInvalidPayload() throws Exception {
        Product product =
                persisted(Product.create(ProductContent.from(minimalProduct("ABC123", leaf.key()), leaf.id()), T0), 0);
        tools.jackson.databind.node.ObjectNode payload = json.valueToTree(ProductUpsertedPayloadV1.of(product, leaf));
        payload.put("sku", "abc-123");
        payload.putNull("brand");

        assertThat(SCHEMA.validate(payload)).hasSize(2);
    }

    @Test
    void refusesACategoryThatIsNotTheProducts() throws Exception {
        Product product =
                persisted(Product.create(ProductContent.from(minimalProduct("ABC123", leaf.key()), leaf.id()), T0), 0);

        assertThatThrownBy(() -> ProductUpsertedPayloadV1.of(product, root))
                .isInstanceOf(IllegalArgumentException.class);
    }

    @Test
    void categoryPathRunsFromTheRootToTheCategory() {
        assertThat(root.path()).containsExactly(root.id());
        assertThat(leaf.path()).isEqualTo(List.of(root.id(), leaf.id()));
    }

    /** Simulates what persisting does to the version (assigned by Hibernate on persist and bumped on update). */
    private static Product persisted(Product product, long version) throws ReflectiveOperationException {
        Field field = Product.class.getDeclaredField("version");
        field.setAccessible(true);
        field.set(product, version);
        return product;
    }
}
