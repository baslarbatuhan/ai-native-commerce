package com.ainativecommerce.commerce;

import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.modulith.Modulithic;

/**
 * Commerce service: a Spring Modulith modular monolith. Each direct sub-package is an application module;
 * {@code shared} (value types) and {@code outbox} (transactional outbox) are shared modules that every module may
 * use.
 */
@SpringBootApplication
@Modulithic(sharedModules = {"shared", "outbox"})
public class CommerceApplication {

    public static void main(String[] args) {
        SpringApplication.run(CommerceApplication.class, args);
    }
}
