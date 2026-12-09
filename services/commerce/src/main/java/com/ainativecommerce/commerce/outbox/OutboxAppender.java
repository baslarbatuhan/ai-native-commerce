package com.ainativecommerce.commerce.outbox;

/**
 * Appends events to the transactional outbox (ADR-0004). The append joins the caller's transaction, so the event
 * commits or rolls back together with the state change it describes. Calling it without an active transaction is
 * an error.
 */
public interface OutboxAppender {

    void append(OutboxMessage message);
}
