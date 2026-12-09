# CLAUDE.md

AI-native, bilingual (TR/EN) e-commerce portfolio project. **`SPEC.md` is the source of truth for scope and
sequencing. Read the relevant section before starting any increment.** Decisions live in `docs/adr/`.

## Working agreement

- **Claude writes all code.** The owner (Batuhan) approves plans, reviews PRs and decides scope and cost.
  Never leave `TODO(human)` work or ask the owner to write code.
- Talk to the owner in **Turkish**. Everything committed to the repo (code, docs, commits, PRs) is in **English**.
- Make technical decisions yourself and record non-trivial ones as an ADR (`/adr` skill). **Ask before anything
  that adds recurring cost** (AWS resources, paid APIs, raising LLM limits).
- All Claude tooling is **project-scoped** (`.claude/settings.json`, `.mcp.json`). Never modify `~/.claude`.
- Development is on **native Windows** and CI on Linux: scripts must be cross-platform. Use `Taskfile.yml`
  tasks and Python helpers, never bash-only scripts.

## Workflow (every increment)

1. Work from a GitHub issue for the SPEC increment (`gh issue view <n>`).
2. **Explore → plan → implement → verify.** Plans for multi-step work go to `docs/plans/`.
3. **API contracts first:** change `contracts/*.yaml` in its own PR before implementing against it.
4. Parallel tasks run in separate git worktrees, max **2–3 agents at once**, split by ownership
   (backend / ai / frontend / devops) so that they don't touch the same files.
5. **Verify before claiming done:** run the tests/linters for what you touched and show the output.
   For UI, attach a Playwright screenshot.
6. PR → CI + `qa-reviewer` → owner merges. Branch: `feat/<issue>-<slug>`, `fix/...`, `chore/...`.
   Conventional Commits. Squash merge.
7. Close-out: update the README/runbook, write ADRs, add a journal entry in `docs/journal/`.

## Definition of Done

Merged via PR with green CI · unit + at least one integration test for new behaviour · contract updated
first if an API changed · new endpoints traced and visible in Grafana · docs/ADR/journal updated.

## Commands

All commands go through Task (`task --list` shows everything). Tool versions are pinned in `mise.toml`
(`mise install`).

| Task | What |
|---|---|
| `task setup` | Install pinned tools + pre-commit hooks |
| `task dev` | Start dev dependencies (Postgres+pgvector, Keycloak, Grafana LGTM) |
| `task dev:down` | Stop them (`task dev:reset` also wipes volumes) |
| `task lint` / `task test` | Run all linters / tests |

## Repo map

`apps/storefront` (Next.js) · `services/commerce` (Spring Boot, Modulith) · `services/ai` (FastAPI, LangGraph)
· `contracts/` (OpenAPI) · `data/` (seed + eval) · `deploy/` (compose, helm) · `infra/terraform` ·
`docs/` (Obsidian vault: adr, plans, runbooks, journal) · `.claude/` (agents, skills, hooks).
Each service has its own `CLAUDE.md` with stack-specific commands and conventions once it exists.

## Rules

- Never commit secrets. `.env` files are gitignored; commit `.env.example` with placeholder values.
- Use **Context7** before writing code against a library API you haven't verified in this session
  (Spring Boot 4, Next.js, LangGraph change quickly).
- Dev dependencies run in Docker; no locally installed Postgres/Keycloak.
- No LLM calls in Phase 1. Any later LLM call goes through the ai-service gateway and its budget guard.
- No `terraform apply/destroy` and no `kubectl`/`helm` against non-`kind-*` contexts without the owner's
  explicit approval (a hook enforces this).

## graphify

This project has a knowledge graph at graphify-out/ with god nodes, community structure, and cross-file relationships.

Rules:
- When graphify-out/graph.json exists, use the graph before your first grep, search or source-file read for a codebase question, and put this rule in every subagent prompt that explores code. For a precise structural lookup, run a terse `file:line` command — `graphify def NAME`, `graphify callers NAME` / `graphify callees NAME` (add `--depth 3` for callers of callers), `graphify chain FROM TO`, `graphify importers FILE`, `graphify tests NAME`, or `graphify outline FILE`; `callers` already cross-checks with rg, so do not grep again to confirm. Use `graphify query "<question>"` for a broad question about how a feature spans files. Read raw files only for the lines these commands point to. Use `graphify path "<A>" "<B>"` for relationships and `graphify explain "<concept>"` for focused concepts. When the answer is under a Markdown heading, `graphify section "<heading>"` prints that section's text, so the .md need not be opened. These return a scoped subgraph, usually much smaller than GRAPH_REPORT.md or raw grep output.
- If graphify-out/wiki/index.md exists, use it for broad navigation instead of raw source browsing.
- Read graphify-out/GRAPH_REPORT.md only for broad architecture review or when query/path/explain do not surface enough context.
- After modifying code, run `graphify update .` to keep the graph current (AST-only, no API cost).
- graphify-out/ is gitignored in this repo: every clone builds its own graph (`graphify update .`). Never commit it.
