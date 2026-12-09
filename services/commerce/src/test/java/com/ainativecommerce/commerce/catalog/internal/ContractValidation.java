package com.ainativecommerce.commerce.catalog.internal;

import java.io.IOException;
import java.io.InputStream;
import java.io.UncheckedIOException;
import java.util.ArrayList;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import tools.jackson.databind.JsonNode;
import tools.jackson.dataformat.yaml.YAMLMapper;

/**
 * Reads {@code contracts/commerce.yaml} (the classpath copy the build makes, ADR-0008) and validates response bodies
 * against the schema the contract documents for an operation, status and media type. Schemas are evaluated with
 * networknt's OpenAPI 3.1 dialect ({@link ContractSchema#openApi}), with format assertions on.
 *
 * <p>It also enumerates the contract's operations, documented responses and constrained parameters, so tests can
 * fail when the contract gains something the tests do not cover.
 */
public final class ContractValidation {

    /** Schema keywords that constrain a parameter value (what the parameter-violation test must cover). */
    public static final Set<String> CONSTRAINT_KEYWORDS =
            Set.of("pattern", "format", "enum", "minimum", "maximum", "minLength", "maxLength", "type");

    private static final List<String> HTTP_METHODS = List.of("get", "put", "post", "delete", "patch");
    private static final ContractValidation COMMERCE_API = new ContractValidation(ContractSchema.COMMERCE_API);

    /** A response the contract documents. */
    public record DocumentedResponse(String operationId, int status, String mediaType, String schemaPointer) {}

    /**
     * A path or query parameter of an operation.
     *
     * @param constraints the {@link #CONSTRAINT_KEYWORDS} of its (resolved) schema; {@code type} only for non-string
     *     types, since any value is a string
     */
    public record Parameter(String operationId, String name, String in, Set<String> constraints) {}

    private final String location;
    private final JsonNode document;
    private final Map<String, ContractSchema> schemas = new ConcurrentHashMap<>();

    private ContractValidation(String location) {
        this.location = location;
        try (InputStream in = ContractValidation.class.getClassLoader().getResourceAsStream(location)) {
            Objects.requireNonNull(in, () -> location + " is not on the classpath (see pom.xml <resources>)");
            this.document = YAMLMapper.builder().build().readTree(in);
        } catch (IOException e) {
            throw new UncheckedIOException(e);
        }
    }

    public static ContractValidation commerceApi() {
        return COMMERCE_API;
    }

    /** Every operation id, in document order. */
    public List<String> operationIds() {
        List<String> ids = new ArrayList<>();
        forEachOperation((path, method, operation) ->
                ids.add(operation.required("operationId").asString()));
        return ids;
    }

    /** Every documented response with a body, for every operation. */
    public List<DocumentedResponse> responses() {
        List<DocumentedResponse> responses = new ArrayList<>();
        forEachOperation((path, method, operation) -> {
            String operationId = operation.required("operationId").asString();
            for (Map.Entry<String, JsonNode> response :
                    operation.required("responses").properties()) {
                String base = "/paths/" + escape(path) + "/" + method + "/responses/" + escape(response.getKey());
                JsonNode node = response.getValue();
                if (node.has("$ref")) {
                    base = localPointer(node.get("$ref").asString());
                    node = at(base);
                }
                JsonNode content = node.path("content");
                for (Map.Entry<String, JsonNode> media : content.properties()) {
                    JsonNode schema = media.getValue().required("schema");
                    String pointer = schema.has("$ref")
                            ? localPointer(schema.get("$ref").asString())
                            : base + "/content/" + escape(media.getKey()) + "/schema";
                    responses.add(new DocumentedResponse(
                            operationId, Integer.parseInt(response.getKey()), media.getKey(), pointer));
                }
            }
        });
        return responses;
    }

    /** The documented response of {@code operationId} for {@code status} (exactly one media type expected). */
    public DocumentedResponse response(String operationId, int status) {
        List<DocumentedResponse> matches = responses().stream()
                .filter(r -> r.operationId().equals(operationId) && r.status() == status)
                .toList();
        if (matches.size() != 1) {
            throw new AssertionError(
                    "Contract documents " + matches.size() + " bodies for " + operationId + " " + status);
        }
        return matches.getFirst();
    }

    /**
     * Validates a response against the contract.
     *
     * @return the problems found, empty when the status, media type and body match the contract
     */
    public List<String> validate(String operationId, int status, String contentType, JsonNode body) {
        DocumentedResponse documented;
        try {
            documented = response(operationId, status);
        } catch (AssertionError e) {
            return List.of(e.getMessage());
        }
        List<String> problems = new ArrayList<>();
        if (!mediaTypeOf(contentType).equals(documented.mediaType())) {
            problems.add("Content-Type " + contentType + " is not the documented " + documented.mediaType());
        }
        problems.addAll(schema(documented.schemaPointer()).validate(body));
        return problems;
    }

    /** Validates {@code instance} against the schema at a JSON pointer of the document, e.g. a component schema. */
    public List<String> validateSchema(String jsonPointer, JsonNode instance) {
        return schema(jsonPointer).validate(instance);
    }

    /** The node at a JSON pointer of the document, e.g. {@code /components/schemas/ProductSort/enum}. */
    public JsonNode node(String jsonPointer) {
        return at(jsonPointer);
    }

    /**
     * Every path and query parameter of every operation (path-item and operation level), with its constraint
     * keywords.
     *
     * @throws IllegalStateException if a parameter schema uses a construct this flat keyword scan cannot see through
     *     ({@code allOf}, {@code anyOf}, {@code oneOf}, {@code not}, conditionals, or {@code $ref} with sibling
     *     constraints), so the completeness check in {@code ParameterViolationIT} can never pass vacuously
     */
    public List<Parameter> parameters() {
        List<Parameter> parameters = new ArrayList<>();
        forEachOperation((path, method, operation) -> {
            String operationId = operation.required("operationId").asString();
            List<JsonNode> declared = new ArrayList<>();
            document.required("paths").required(path).path("parameters").forEach(declared::add);
            operation.path("parameters").forEach(declared::add);
            for (JsonNode parameter : declared) {
                JsonNode resolved = resolve(parameter);
                String name = resolved.required("name").asString();
                if (!resolved.has("schema")) {
                    throw new IllegalStateException(operationId + " parameter " + name
                            + " has no schema (content-based parameters are not supported by this check)");
                }
                JsonNode schema = resolveFlatSchema(resolved.get("schema"), operationId + " parameter " + name);
                Set<String> constraints = new LinkedHashSet<>();
                for (String keyword : CONSTRAINT_KEYWORDS) {
                    if (schema.has(keyword)) {
                        constraints.add(keyword);
                    }
                }
                if ("string".equals(schema.path("type").asString())) {
                    constraints.remove("type");
                }
                parameters.add(
                        new Parameter(operationId, name, resolved.required("in").asString(), Set.copyOf(constraints)));
            }
        });
        return parameters;
    }

    /** Keywords whose constraints a flat scan of one schema object would miss. */
    static final Set<String> COMPOSITION_KEYWORDS =
            Set.of("allOf", "anyOf", "oneOf", "not", "if", "then", "else", "dependentSchemas", "$dynamicRef");

    /**
     * Follows {@code $ref}s to the schema object that holds the constraints, failing fast on anything that would
     * hide constraints from {@link #CONSTRAINT_KEYWORDS}: composition keywords, or a {@code $ref} with sibling
     * constraint keywords (allowed in OpenAPI 3.1, but then constraints live in two places).
     */
    private JsonNode resolveFlatSchema(JsonNode schema, String where) {
        JsonNode current = schema;
        while (true) {
            for (String keyword : COMPOSITION_KEYWORDS) {
                if (current.has(keyword)) {
                    throw new IllegalStateException(where + " uses '" + keyword
                            + "': ContractValidation.parameters() only reads flat schemas; extend it (and the"
                            + " parameter-violation cases) before using composed parameter schemas");
                }
            }
            if (!current.has("$ref")) {
                return current;
            }
            for (String keyword : CONSTRAINT_KEYWORDS) {
                if (current.has(keyword)) {
                    throw new IllegalStateException(where + " has '" + keyword
                            + "' next to '$ref': move the constraint into the referenced schema");
                }
            }
            current = at(localPointer(current.get("$ref").asString()));
        }
    }

    /** A contract document other than {@code commerce.yaml}, for testing this helper. */
    static ContractValidation load(String classpathLocation) {
        return new ContractValidation(classpathLocation);
    }

    private ContractSchema schema(String pointer) {
        return schemas.computeIfAbsent(pointer, p -> ContractSchema.openApi(location, p));
    }

    private interface OperationVisitor {
        void visit(String path, String method, JsonNode operation);
    }

    private void forEachOperation(OperationVisitor visitor) {
        for (Map.Entry<String, JsonNode> path : document.required("paths").properties()) {
            for (String method : HTTP_METHODS) {
                JsonNode operation = path.getValue().get(method);
                if (operation != null) {
                    visitor.visit(path.getKey(), method, operation);
                }
            }
        }
    }

    private JsonNode resolve(JsonNode node) {
        JsonNode current = node;
        while (current.has("$ref")) {
            current = at(localPointer(current.get("$ref").asString()));
        }
        return current;
    }

    private JsonNode at(String pointer) {
        JsonNode node = document.at(pointer);
        if (node.isMissingNode()) {
            throw new IllegalArgumentException("No node at " + pointer + " in " + location);
        }
        return node;
    }

    private static String localPointer(String ref) {
        if (!ref.startsWith("#/")) {
            throw new IllegalArgumentException("Only local $refs are supported: " + ref);
        }
        return ref.substring(1);
    }

    private static String escape(String segment) {
        return segment.replace("~", "~0").replace("/", "~1");
    }

    private static String mediaTypeOf(String contentType) {
        int semicolon = contentType.indexOf(';');
        return (semicolon < 0 ? contentType : contentType.substring(0, semicolon)).trim();
    }
}
