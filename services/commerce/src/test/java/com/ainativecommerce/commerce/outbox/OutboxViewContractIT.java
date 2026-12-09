package com.ainativecommerce.commerce.outbox;

import static org.assertj.core.api.Assertions.assertThat;

import com.ainativecommerce.commerce.CommerceIntegrationTest;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.core.io.ClassPathResource;
import org.springframework.jdbc.core.simple.JdbcClient;

/**
 * The migrated view {@code commerce.catalog_events_v1} matches its consumer contract
 * {@code contracts/events/catalog_events_v1.md} (read from the classpath copy of {@code contracts/}): column names
 * and order, types, and nullability. Postgres reports every view column as nullable, so nullability is checked on
 * the backing table {@code commerce.outbox_event}.
 */
@CommerceIntegrationTest
class OutboxViewContractIT {

    /** {@code | `id` | `bigint` | NOT NULL | ... |} rows of the contract's column table. */
    private static final Pattern COLUMN_ROW =
            Pattern.compile("^\\| `([a-z_]+)` \\| `([a-z0-9]+)` \\| (NOT NULL|NULL) \\|", Pattern.MULTILINE);

    /** Contract type names to Postgres {@code udt_name}s. */
    private static final Map<String, String> UDT_NAMES = Map.of("bigint", "int8", "integer", "int4");

    private static final List<ContractColumn> CONTRACT = new ArrayList<>();

    @Autowired
    JdbcClient jdbc;

    record ContractColumn(String name, String type, boolean nullable) {}

    @BeforeAll
    static void readContract() throws IOException {
        String markdown = new ClassPathResource("contracts/events/catalog_events_v1.md")
                .getContentAsString(StandardCharsets.UTF_8);
        Matcher m = COLUMN_ROW.matcher(markdown);
        while (m.find()) {
            CONTRACT.add(new ContractColumn(m.group(1), m.group(2), m.group(3).equals("NULL")));
        }
        assertThat(CONTRACT).as("columns parsed from the contract").hasSize(9);
    }

    @Test
    void viewHasTheContractsColumnsInOrder() {
        List<String> columns = jdbc.sql("""
                        SELECT column_name FROM information_schema.columns
                        WHERE table_schema = 'commerce' AND table_name = 'catalog_events_v1'
                        ORDER BY ordinal_position""").query(String.class).list();

        assertThat(columns)
                .containsExactlyElementsOf(
                        CONTRACT.stream().map(ContractColumn::name).toList());
    }

    @Test
    void viewColumnTypesMatchTheContract() {
        Map<String, String> actual = new LinkedHashMap<>();
        jdbc.sql("""
                        SELECT column_name, udt_name FROM information_schema.columns
                        WHERE table_schema = 'commerce' AND table_name = 'catalog_events_v1'""")
                .query((rs, n) -> actual.put(rs.getString(1), rs.getString(2)))
                .list();

        for (ContractColumn column : CONTRACT) {
            assertThat(actual.get(column.name()))
                    .as("type of %s", column.name())
                    .isEqualTo(UDT_NAMES.getOrDefault(column.type(), column.type()));
        }
    }

    @Test
    void backingTableNullabilityMatchesTheContract() {
        Map<String, Boolean> nullable = new LinkedHashMap<>();
        jdbc.sql("""
                        SELECT column_name, is_nullable FROM information_schema.columns
                        WHERE table_schema = 'commerce' AND table_name = 'outbox_event'""")
                .query((rs, n) -> nullable.put(rs.getString(1), rs.getString(2).equals("YES")))
                .list();

        for (ContractColumn column : CONTRACT) {
            assertThat(nullable.get(column.name()))
                    .as("nullability of %s", column.name())
                    .isEqualTo(column.nullable());
        }
    }

    @Test
    void viewSelectsProductEventsOnly() {
        String definition = jdbc.sql("SELECT pg_get_viewdef('commerce.catalog_events_v1'::regclass, true)")
                .query(String.class)
                .single();

        assertThat(definition.replaceAll("\\s+", " "))
                .containsPattern(
                        "FROM commerce\\.outbox_event WHERE (outbox_event\\.)?aggregate_type = 'product'::text;?$");
    }

    @Test
    void cursorIndexExists() {
        List<String> indexes = jdbc.sql("""
                        SELECT indexdef FROM pg_indexes WHERE schemaname = 'commerce' AND tablename = 'outbox_event'""").query(String.class).list();

        assertThat(indexes).anySatisfy(def -> assertThat(def).contains("(tx_id, id)"));
    }

    @Test
    void txIdDefaultsToTheWritingTransactionsId() {
        // Gap safety (the xmin filter of the polling query) depends on tx_id being the writer's own xid.
        String txIdDefault = jdbc.sql("""
                        SELECT column_default FROM information_schema.columns
                        WHERE table_schema = 'commerce' AND table_name = 'outbox_event' AND column_name = 'tx_id'""").query(String.class).single();

        assertThat(txIdDefault).isEqualTo("pg_current_xact_id()");
    }
}
