# Project knowledge base

This folder is an **Obsidian vault** (open `docs/` as a vault) and is versioned with the code.
`SPEC.md` at the repo root defines scope; this vault records how and why we build it.

| Folder | Contents |
|---|---|
| [adr/](adr/) | Architecture Decision Records: one decision per file, numbered, immutable once accepted (supersede, don't edit) |
| [plans/](plans/) | Increment plans written by the `architect` agent before implementation |
| [runbooks/](runbooks/) | How to operate things: local setup, deploys, incident steps |
| [journal/](journal/) | Weekly notes and phase retrospectives (ISO week: `2026-W50.md`) |
| `graph/` | Optional local graphify export for browsing in Obsidian (`graphify export obsidian --dir docs/graph`). Gitignored, so regenerate it rather than committing it |

## Decision log

```dataview
TABLE status, date
FROM "adr"
WHERE number
SORT number ASC
```

<!-- The Dataview block above renders in Obsidian with the Dataview plugin; on GitHub, browse adr/. -->
