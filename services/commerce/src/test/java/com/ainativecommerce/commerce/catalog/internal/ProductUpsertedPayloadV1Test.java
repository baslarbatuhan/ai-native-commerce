package com.ainativecommerce.commerce.catalog.internal;

import static com.ainativecommerce.commerce.catalog.internal.TestProducts.fullProduct;
import static com.ainativecommerce.commerce.catalog.internal.TestProducts.minimalProduct;
import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import com.ainativecommerce.commerce.shared.LocalizedText;
import java.io.InputStream;
import java.lang.reflect.Field;
import java.time.Instant;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;
import tools.jackson.databind.node.ObjectNode;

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
        ObjectNode payload = json.valueToTree(ProductUpsertedPayloadV1.of(product, leaf));
        payload.put("sku", "abc-123");
        payload.putNull("brand");

        assertThat(SCHEMA.validate(payload)).hasSize(2);
    }

    /**
     * Producer strictness: the event schema leaves its objects open on purpose (consumers must tolerate new members),
     * so schema validation alone accepts stray members. The producer must still emit only declared members, at every
     * depth: every member must be declared in {@code properties} (or be a value of an {@code additionalProperties}
     * map such as {@code attributes}).
     */
    @Test
    void payloadsContainOnlyMembersTheSchemaDeclares() throws Exception {
        Product full =
                persisted(Product.create(ProductContent.from(fullProduct("B07KXQ9RZ4", leaf.key()), leaf.id()), T0), 3);
        Product minimal =
                persisted(Product.create(ProductContent.from(minimalProduct("ABC123", leaf.key()), leaf.id()), T0), 0);

        assertThat(undeclaredMembers(json.valueToTree(ProductUpsertedPayloadV1.of(full, leaf))))
                .isEmpty();
        assertThat(undeclaredMembers(json.valueToTree(ProductUpsertedPayloadV1.of(minimal, leaf))))
                .isEmpty();
    }

    @Test
    void theStrictnessWalkFindsStrayMembersTheOpenSchemaAccepts() throws Exception {
        Product product =
                persisted(Product.create(ProductContent.from(fullProduct("B07KXQ9RZ4", leaf.key()), leaf.id()), T0), 3);
        ObjectNode payload = json.valueToTree(ProductUpsertedPayloadV1.of(product, leaf));
        ((ObjectNode) payload.get("highlights")).put("empty", false); // the T3 bug: an isEmpty() accessor
        ((ObjectNode) payload.get("images").get(0)).put("alt", "x");
        ((ObjectNode) payload.get("attributes").get("color")).put("de", "Schwarz");
        payload.put("extra", 1);

        assertThat(SCHEMA.validate(payload)).as("the schema itself is open").isEmpty();
        assertThat(undeclaredMembers(payload))
                .containsExactlyInAnyOrder("/highlights/empty", "/images/0/alt", "/attributes/color/de", "/extra");
    }

    @ParameterizedTest
    @ValueSource(
            strings = {
                "{\"allOf\": [{\"properties\": {\"a\": {}}}]}",
                "{\"oneOf\": [{\"properties\": {\"a\": {}}}]}",
                "{\"anyOf\": [{\"properties\": {\"a\": {}}}]}",
                "{\"patternProperties\": {\"^a$\": {}}}",
                "{\"properties\": {\"a\": {\"$ref\": \"#/$defs/A\"}}, \"$defs\": {\"A\": {\"oneOf\": [{}]}}}",
                "{\"properties\": {\"a\": {\"type\": \"array\"}}}"
            })
    void theStrictnessWalkFailsFastOnSchemasItCannotFollow(String schemaJson) {
        JsonNode schema = json.readTree(schemaJson);
        JsonNode payload = json.readTree("{\"a\": [{\"b\": 1}]}");

        assertThatThrownBy(() -> walk(payload, schema, schema, "", new ArrayList<>()))
                .isInstanceOf(IllegalStateException.class)
                .hasMessageMatching("(?s).*(uses '|has no 'items').*");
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

    /** JSON pointers of members of {@code payload} that the event schema does not declare. */
    private List<String> undeclaredMembers(JsonNode payload) throws Exception {
        JsonNode schema;
        try (InputStream in = getClass().getClassLoader().getResourceAsStream(ContractSchema.PRODUCT_UPSERTED_V1)) {
            schema = json.readTree(in);
        }
        List<String> undeclared = new ArrayList<>();
        walk(payload, schema, schema, "", undeclared);
        return undeclared;
    }

    /**
     * Schema keywords the walk cannot follow. Members they declare would be reported as undeclared, or members they
     * forbid would be missed, so the walk fails instead of silently becoming weaker (e.g. for a future v2 schema).
     */
    private static final List<String> UNSUPPORTED_KEYWORDS = List.of(
            "allOf",
            "anyOf",
            "oneOf",
            "not",
            "if",
            "then",
            "else",
            "patternProperties",
            "dependentSchemas",
            "unevaluatedProperties",
            "unevaluatedItems",
            "prefixItems",
            "$dynamicRef");

    private static void walk(JsonNode instance, JsonNode schema, JsonNode root, String pointer, List<String> out) {
        JsonNode resolved = supported(schema, pointer);
        while (resolved.has("$ref")) {
            String ref = resolved.get("$ref").asString();
            assertThat(ref).as("local $ref").startsWith("#/");
            for (String sibling : List.of("properties", "additionalProperties", "items")) {
                if (resolved.has(sibling)) {
                    throw new IllegalStateException("Schema at " + pointer + " has '" + sibling
                            + "' next to '$ref'; the strictness walk only follows one of them");
                }
            }
            JsonNode target = root.at(ref.substring(1));
            if (target.isMissingNode()) {
                throw new IllegalStateException("Unresolvable $ref " + ref + " at " + pointer);
            }
            resolved = supported(target, pointer);
        }
        if (instance.isArray() && !instance.isEmpty() && !resolved.path("items").isObject()) {
            throw new IllegalStateException("Array at " + pointer + " has no 'items' schema to walk into");
        }
        if (instance.isObject()) {
            JsonNode properties = resolved.path("properties");
            JsonNode additional = resolved.path("additionalProperties");
            for (Map.Entry<String, JsonNode> member : instance.properties()) {
                String memberPointer = pointer + "/" + member.getKey();
                if (properties.has(member.getKey())) {
                    walk(member.getValue(), properties.get(member.getKey()), root, memberPointer, out);
                } else if (additional.isObject()) {
                    walk(member.getValue(), additional, root, memberPointer, out);
                } else {
                    out.add(memberPointer);
                }
            }
        } else if (instance.isArray()) {
            JsonNode items = resolved.get("items");
            for (int i = 0; i < instance.size(); i++) {
                walk(instance.get(i), items, root, pointer + "/" + i, out);
            }
        }
    }

    private static JsonNode supported(JsonNode schema, String pointer) {
        for (String keyword : UNSUPPORTED_KEYWORDS) {
            if (schema.has(keyword)) {
                throw new IllegalStateException("Schema for " + (pointer.isEmpty() ? "/" : pointer) + " uses '"
                        + keyword + "', which the strictness walk does not support; extend the walk first");
            }
        }
        return schema;
    }

    /** Simulates what persisting does to the version (assigned by Hibernate on persist and bumped on update). */
    private static Product persisted(Product product, long version) throws ReflectiveOperationException {
        Field field = Product.class.getDeclaredField("version");
        field.setAccessible(true);
        field.set(product, version);
        return product;
    }
}
