package com.ainativecommerce.commerce.catalog.internal;

import static com.ainativecommerce.commerce.catalog.internal.TestProducts.fullProduct;
import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import com.ainativecommerce.commerce.catalog.ProductImage;
import com.ainativecommerce.commerce.catalog.ProductImport;
import com.ainativecommerce.commerce.catalog.ProductUpserted;
import com.ainativecommerce.commerce.outbox.OutboxAppender;
import com.ainativecommerce.commerce.outbox.OutboxMessage;
import com.ainativecommerce.commerce.shared.LocalizedText;
import io.micrometer.tracing.Tracer;
import java.lang.reflect.Field;
import java.time.Instant;
import java.util.List;
import java.util.Optional;
import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;
import org.springframework.beans.factory.ObjectProvider;
import tools.jackson.databind.json.JsonMapper;

/** The projector is the last guard: it never appends a payload that violates the v1 event schema. */
class OutboxProjectorTest {

    private static final Instant T0 = Instant.parse("2026-12-09T10:00:00Z");

    private final ProductRepository products = mock(ProductRepository.class);
    private final CategoryRepository categories = mock(CategoryRepository.class);
    private final OutboxAppender outbox = mock(OutboxAppender.class);

    @SuppressWarnings("unchecked")
    private final ObjectProvider<Tracer> tracer = mock(ObjectProvider.class);

    private final OutboxProjector projector = new OutboxProjector(
            products, categories, outbox, tracer, JsonMapper.builder().build());

    private final Category category = Category.create("home", null, 0, LocalizedText.of("Home", "Ev"), T0);

    private Product stored(ProductImport imported) throws ReflectiveOperationException {
        Product product = Product.create(ProductContent.from(imported, category.id()), T0);
        Field version = Product.class.getDeclaredField("version");
        version.setAccessible(true);
        version.set(product, 0L);
        when(products.findById(product.id())).thenReturn(Optional.of(product));
        when(categories.findById(category.id())).thenReturn(Optional.of(category));
        return product;
    }

    @Test
    void appendsAValidPayload() throws Exception {
        Product product = stored(fullProduct("SKU1", "home"));

        projector.on(new ProductUpserted(product.id(), 0));

        ArgumentCaptor<OutboxMessage> message = ArgumentCaptor.forClass(OutboxMessage.class);
        verify(outbox).append(message.capture());
        assertThat(message.getValue().aggregateType()).isEqualTo("product");
        assertThat(message.getValue().eventType()).isEqualTo("catalog.product.upserted");
        assertThat(message.getValue().aggregateId()).isEqualTo(product.id());
    }

    @Test
    void refusesAPayloadThatViolatesTheEventSchema() throws Exception {
        ProductImport valid = fullProduct("SKU1", "home");
        ProductImport insecureImage = new ProductImport(
                valid.sku(),
                valid.categoryKey(),
                valid.status(),
                valid.name(),
                valid.description(),
                valid.highlights(),
                valid.brand(),
                valid.attributes(),
                valid.price(),
                valid.stockQuantity(),
                List.of(new ProductImage("http://insecure.example/a.jpg", null, null)));
        Product product = stored(insecureImage);

        assertThatThrownBy(() -> projector.on(new ProductUpserted(product.id(), 0)))
                .isInstanceOf(IllegalStateException.class)
                .hasMessageContaining("catalog.product.upserted.v1")
                .hasMessageContaining("/images/0/url");
        verify(outbox, never()).append(any());
    }
}
