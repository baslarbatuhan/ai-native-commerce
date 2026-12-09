package com.ainativecommerce.commerce.catalog.internal;

import com.ainativecommerce.commerce.catalog.ProductUpserted;
import com.ainativecommerce.commerce.outbox.OutboxAppender;
import com.ainativecommerce.commerce.outbox.OutboxMessage;
import com.ainativecommerce.commerce.outbox.TraceParents;
import io.micrometer.tracing.Tracer;
import java.util.List;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.context.event.EventListener;
import org.springframework.core.Ordered;
import org.springframework.core.annotation.Order;
import org.springframework.stereotype.Component;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/**
 * Projects {@link ProductUpserted} into one {@code catalog.product.upserted} outbox row. It is a synchronous
 * {@link EventListener}, so it runs inside the publishing transaction: the product change and its outbox row commit
 * or roll back together (ADR-0004). It runs first among the event's listeners.
 *
 * <p>The outbox is append-only and replayed by consumers, so an invalid payload would be a poison event forever.
 * As the last guard, the exact JSON that is appended is validated against
 * {@code catalog.product.upserted.v1.schema.json}; a violation fails (and rolls back) the whole write.
 */
@Component
class OutboxProjector {

    private static final ContractSchema PAYLOAD_SCHEMA = ContractSchema.load(ContractSchema.PRODUCT_UPSERTED_V1);

    private final ProductRepository products;
    private final CategoryRepository categories;
    private final OutboxAppender outbox;
    private final ObjectProvider<Tracer> tracer;
    private final JsonMapper jsonMapper;

    OutboxProjector(
            ProductRepository products,
            CategoryRepository categories,
            OutboxAppender outbox,
            ObjectProvider<Tracer> tracer,
            JsonMapper jsonMapper) {
        this.products = products;
        this.categories = categories;
        this.outbox = outbox;
        this.tracer = tracer;
        this.jsonMapper = jsonMapper;
    }

    @EventListener
    @Order(Ordered.HIGHEST_PRECEDENCE)
    @Transactional(propagation = Propagation.MANDATORY)
    void on(ProductUpserted event) {
        Product product = products.findById(event.productId())
                .orElseThrow(() -> new IllegalStateException("Product " + event.productId() + " not found"));
        if (product.persistedVersion() != event.version()) {
            throw new IllegalStateException("Product " + product.id() + " is at version " + product.persistedVersion()
                    + ", event says " + event.version());
        }
        Category category = categories
                .findById(product.categoryId())
                .orElseThrow(() -> new IllegalStateException("Category " + product.categoryId() + " not found"));
        JsonNode payload = jsonMapper.valueToTree(ProductUpsertedPayloadV1.of(product, category));
        List<String> violations = PAYLOAD_SCHEMA.validate(payload);
        if (!violations.isEmpty()) {
            throw new IllegalStateException("Outbox payload of product " + product.sku()
                    + " violates catalog.product.upserted.v1: " + String.join("; ", violations));
        }
        outbox.append(new OutboxMessage(
                ProductUpsertedPayloadV1.AGGREGATE_TYPE,
                product.id(),
                ProductUpsertedPayloadV1.EVENT_TYPE,
                ProductUpsertedPayloadV1.SCHEMA_VERSION,
                payload,
                TraceParents.current(tracer.getIfAvailable())));
    }
}
