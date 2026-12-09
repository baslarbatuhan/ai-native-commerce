---
name: adr
description: Write an Architecture Decision Record in docs/adr/ for a technical decision (stack/library choice, data model, infrastructure, cost trade-off, superseding an earlier decision). Use whenever a non-trivial decision is made or changed in this project.
---

# Writing an ADR

1. **Number:** list `docs/adr/` and take the next free 4-digit number. File name:
   `docs/adr/NNNN-kebab-case-title.md`.
2. **Start from** `docs/adr/0000-template.md`. Keep the frontmatter (`number` as an integer, `status`, `date`
   as today's date, `tags`). Status is `proposed` unless the owner has already agreed, then `accepted`.
3. **Context:** cite the SPEC section and the constraints that matter (the budget is always one).
4. **Options:** at least two real options with honest pros/cons and a **cost line**. Verify version numbers,
   licences and prices from primary sources (Context7, official docs) and link them. Never rely on memory.
5. **Decision and consequences:** one clear choice and the trade-offs accepted. Follow-ups reference SPEC increments.
6. **Revisit when:** a measurable trigger.
7. **Superseding:** never rewrite an accepted ADR. Create a new one and set the old one's status to
   `superseded by ADR-NNNN` (the only edit allowed to an accepted ADR).
8. **Index:** add a row to the "Decision log" table in `docs/README.md`, in number order:
   `| [NNNN](adr/NNNN-kebab-case-title.md) | <title from the frontmatter> | <status> | <date> |`. Whenever an ADR's
   status changes (accepted, superseded, deprecated), update its row in the same PR. Every file in `docs/adr/`
   except the template has exactly one row. The docs are plain Markdown (no Obsidian/Dataview queries).
9. If the decision changes scope or sequencing, update `SPEC.md` in the same PR.

Keep it under about 80 lines. It's a record, not an essay.
