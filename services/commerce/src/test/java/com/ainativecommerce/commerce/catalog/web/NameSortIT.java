package com.ainativecommerce.commerce.catalog.web;

import static com.ainativecommerce.commerce.catalog.internal.TestProducts.category;
import static com.ainativecommerce.commerce.catalog.internal.TestProducts.minimalProduct;
import static com.ainativecommerce.commerce.catalog.internal.TestProducts.sku;
import static com.ainativecommerce.commerce.catalog.internal.TestProducts.token;
import static org.assertj.core.api.Assertions.assertThat;

import com.ainativecommerce.commerce.CommerceIntegrationTest;
import com.ainativecommerce.commerce.catalog.CatalogImport;
import com.ainativecommerce.commerce.catalog.CatalogImportBatch;
import com.ainativecommerce.commerce.catalog.ProductImport;
import com.ainativecommerce.commerce.shared.LocalizedText;
import java.util.ArrayList;
import java.util.List;
import java.util.UUID;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.TestInstance;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.test.web.servlet.assertj.MockMvcTester;
import tools.jackson.databind.json.JsonMapper;

/**
 * {@code name_tr_asc} sorts with the ICU Turkish collation of {@code name_tr} ({@code c < ç}, dotless {@code ı < i},
 * {@code s < ş}), and {@code name_en_asc} with the root collation, where the accented letters sort with their base
 * letters. Runs on the same Postgres image as dev, so a missing ICU collation fails here.
 */
@CommerceIntegrationTest
@AutoConfigureMockMvc
@TestInstance(TestInstance.Lifecycle.PER_CLASS)
class NameSortIT {

    /** The same names in both locales, in import order (deliberately not sorted). */
    private static final List<String> NAMES = List.of("Şeker", "Işık", "Cuma", "Sucuk", "Çorba", "İğne");

    @Autowired
    MockMvcTester mvc;

    @Autowired
    JsonMapper json;

    @Autowired
    CatalogImport catalogImport;

    @Autowired
    JdbcClient jdbc;

    ContractClient api;
    UUID categoryId;

    @BeforeAll
    void importProducts() {
        api = new ContractClient(mvc, json);
        String token = token();
        List<ProductImport> products = new ArrayList<>();
        for (int i = 0; i < NAMES.size(); i++) {
            ProductImport p = minimalProduct(sku(token, i), token);
            products.add(new ProductImport(
                    p.sku(),
                    p.categoryKey(),
                    p.status(),
                    LocalizedText.of(NAMES.get(i), NAMES.get(i)),
                    null,
                    null,
                    null,
                    null,
                    p.price(),
                    p.stockQuantity(),
                    null));
        }
        catalogImport.importCatalog(new CatalogImportBatch(List.of(category(token, token)), products));
        categoryId = jdbc.sql("SELECT id FROM commerce.category WHERE key = ?")
                .param(token)
                .query(UUID.class)
                .single();
    }

    @Test
    void turkishNameSortUsesTheTurkishAlphabet() {
        assertThat(names("name_tr_asc")).containsExactly("Cuma", "Çorba", "Işık", "İğne", "Sucuk", "Şeker");
    }

    @Test
    void englishNameSortTreatsAccentedLettersLikeTheirBaseLetters() {
        assertThat(names("name_en_asc")).containsExactly("Çorba", "Cuma", "İğne", "Işık", "Şeker", "Sucuk");
    }

    private List<String> names(String sort) {
        return api
                .get("listProducts", "/api/v1/products?categoryId=" + categoryId + "&sort=" + sort)
                .body()
                .get("content")
                .values()
                .stream()
                .map(n -> n.get("name").get("tr").asString())
                .toList();
    }
}
