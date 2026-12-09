package com.ainativecommerce.commerce.outbox;

import static org.assertj.core.api.Assertions.assertThat;

import com.ainativecommerce.commerce.CommerceIntegrationTest;
import java.sql.Connection;
import java.sql.PreparedStatement;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.util.ArrayList;
import java.util.List;
import java.util.UUID;
import javax.sql.DataSource;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;

/**
 * The consumer query of {@code contracts/events/catalog_events_v1.md} never skips a row when transactions commit
 * out of order (ADR-0004). Two writer connections are interleaved by hand: the first allocates the lower
 * {@code id} but commits last.
 */
@CommerceIntegrationTest
class GapSafePollingIT {

    /** The contract's polling query, verbatim apart from JDBC placeholders. */
    private static final String POLL = """
            SELECT id, tx_id::text AS tx_id, event_id, event_type, schema_version,
                   aggregate_id, payload, occurred_at, trace_parent
            FROM commerce.catalog_events_v1
            WHERE (tx_id, id) > (?::xid8, ?)
              AND tx_id < pg_snapshot_xmin(pg_current_snapshot())
            ORDER BY tx_id, id
            LIMIT ?
            """;

    private static final String INSERT = """
            INSERT INTO commerce.outbox_event (aggregate_type, aggregate_id, event_type, schema_version, payload)
            VALUES ('product', ?, 'catalog.product.upserted', 1, '{}'::jsonb)
            RETURNING id, event_id
            """;

    @Autowired
    DataSource dataSource;

    record Row(long id, String txId, UUID eventId) {}

    /** A consumer with the contract's cursor semantics: start at ('0', 0), advance after each batch. */
    final class Consumer {
        String lastTxId = "0";
        long lastId = 0;
        final List<UUID> received = new ArrayList<>();

        void poll() throws SQLException {
            try (Connection c = dataSource.getConnection();
                    PreparedStatement ps = c.prepareStatement(POLL)) {
                ps.setString(1, lastTxId);
                ps.setLong(2, lastId);
                ps.setInt(3, 1000);
                try (ResultSet rs = ps.executeQuery()) {
                    while (rs.next()) {
                        Row row =
                                new Row(rs.getLong("id"), rs.getString("tx_id"), rs.getObject("event_id", UUID.class));
                        received.add(row.eventId());
                        lastTxId = row.txId();
                        lastId = row.id();
                    }
                }
            }
        }
    }

    /** The broken alternative the contract warns about: {@code id > cursor} alone. */
    final class NaiveConsumer {
        long lastId = 0;
        final List<UUID> received = new ArrayList<>();

        void poll() throws SQLException {
            try (Connection c = dataSource.getConnection();
                    PreparedStatement ps = c.prepareStatement(
                            "SELECT id, event_id FROM commerce.catalog_events_v1 WHERE id > ? ORDER BY id")) {
                ps.setLong(1, lastId);
                try (ResultSet rs = ps.executeQuery()) {
                    while (rs.next()) {
                        received.add(rs.getObject("event_id", UUID.class));
                        lastId = rs.getLong("id");
                    }
                }
            }
        }
    }

    @Test
    void outOfOrderCommitsAreNeverSkipped() throws SQLException {
        Consumer consumer = new Consumer();
        NaiveConsumer naive = new NaiveConsumer();
        consumer.poll(); // drain whatever other tests committed
        naive.poll();

        try (Connection first = dataSource.getConnection();
                Connection second = dataSource.getConnection()) {
            first.setAutoCommit(false);
            second.setAutoCommit(false);

            Row early = insert(first); // lower id and lower tx_id, still open
            Row late = insert(second); // higher id, commits first
            assertThat(late.id()).isGreaterThan(early.id());
            assertThat(Long.parseLong(late.txId())).isGreaterThan(Long.parseLong(early.txId()));
            second.commit();

            consumer.poll();
            naive.poll();
            assertThat(consumer.received)
                    .as("rows behind a still-running transaction are held back")
                    .doesNotContain(late.eventId(), early.eventId());
            assertThat(naive.received).contains(late.eventId());

            first.commit();
            consumer.poll();
            naive.poll();
            assertThat(consumer.received).containsSubsequence(early.eventId(), late.eventId());
            assertThat(consumer.received).containsOnlyOnce(early.eventId(), late.eventId());
            assertThat(naive.received)
                    .as("the naive cursor skipped the late commit")
                    .doesNotContain(early.eventId());
        }
    }

    @Test
    void aRolledBackTransactionLeavesNoGapThatBlocksLaterRows() throws SQLException {
        Consumer consumer = new Consumer();
        consumer.poll();

        try (Connection aborted = dataSource.getConnection();
                Connection committed = dataSource.getConnection()) {
            aborted.setAutoCommit(false);
            committed.setAutoCommit(false);
            Row lost = insert(aborted);
            Row kept = insert(committed);
            committed.commit();
            aborted.rollback();
            assertThat(kept.id()).isGreaterThan(lost.id());

            consumer.poll();
            assertThat(consumer.received).contains(kept.eventId()).doesNotContain(lost.eventId());
        }
    }

    private static Row insert(Connection connection) throws SQLException {
        try (PreparedStatement ps = connection.prepareStatement(INSERT)) {
            ps.setObject(1, UUID.randomUUID());
            try (ResultSet rs = ps.executeQuery()) {
                rs.next();
                long id = rs.getLong("id");
                UUID eventId = rs.getObject("event_id", UUID.class);
                try (PreparedStatement tx = connection.prepareStatement("SELECT pg_current_xact_id()::text");
                        ResultSet txRs = tx.executeQuery()) {
                    txRs.next();
                    return new Row(id, txRs.getString(1), eventId);
                }
            }
        }
    }
}
