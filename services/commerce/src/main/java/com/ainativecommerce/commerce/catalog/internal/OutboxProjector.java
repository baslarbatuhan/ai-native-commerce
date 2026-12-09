package com.ainativecommerce.commerce.catalog.internal;

import com.ainativecommerce.commerce.catalog.ProductUpserted;
import com.ainativecommerce.commerce.outbox.OutboxAppender;
import com.ainativecommerce.commerce.outbox.OutboxMessage;
import com.ainativecommerce.commerce.outbox.TraceParents;
import io.micrometer.tracing.Tracer;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.context.event.EventListener;
import org.springframework.core.Ordered;
import org.springframework.core.annotation.Order;
import org.springframework.stereotype.Component;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;

/**
 * Projects {@link ProductUpserted} into one {@code catalog.product.upserted} outbox row. It is a synchronous
 * {@link EventListener}, so it runs inside the publishing transaction: the product change and its outbox row commit
 * or roll back together (ADR-0004). It runs first among the event's listeners.
 */
@Component
class OutboxProjector {

    private final ProductRepository products;
    private final CategoryRepository categories;
    private final OutboxAppender outbox;
    private final ObjectProvider<Tracer> tracer;

    OutboxProjector(
            ProductRepository products,
            CategoryRepository categories,
            OutboxAppender outbox,
            ObjectProvider<Tracer> tracer) {
        this.products = products;
        this.categories = categories;
        this.outbox = outbox;
        this.tracer = tracer;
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
        ProductUpsertedPayloadV1 payload = ProductUpsertedPayloadV1.of(product, category);
        outbox.append(new OutboxMessage(
                ProductUpsertedPayloadV1.AGGREGATE_TYPE,
                product.id(),
                ProductUpsertedPayloadV1.EVENT_TYPE,
                ProductUpsertedPayloadV1.SCHEMA_VERSION,
                payload,
                TraceParents.current(tracer.getIfAvailable())));
    }
}
