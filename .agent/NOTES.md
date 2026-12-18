# NOTES.md — Active Contracts and Runtime Memory

> Stores active runtime contracts, open technical debt, and critical gotchas.
> Historical architectural decisions live in [`docs/adr/decisions.md`](../docs/adr/decisions.md).

---

## How to Use this File

1. Read before planning. Active contracts and gotchas here take precedence over unstated defaults.
2. Keep this file lean: record only active contracts, open debt, and non-obvious gotchas.
3. **CRITICAL INVARIANT:** NEVER create task-specific headings (e.g., `## [Task XX.Y] Description`) in `NOTES.md`. Task history lives in `git log` and `.agent/ARCHIVE.md`; architectural decisions append to [`docs/adr/decisions.md`](../docs/adr/decisions.md).

---

## Active Contracts

| Contract | Producer | Consumer | Schema / Protocol | Notes |
|---|---|---|---|---|
| **Scope & Budget Caps** | Human / Lead | Orchestrator | [`.agent/SCOPE.md`](SCOPE.md) | Defines goals, allowed sources, and hard exhaustion caps |
| **Worker Task Packet** | Orchestrator | Browser / HTTP Worker | [`.agent/prompts/orchestrator.md`](prompts/orchestrator.md) | `task_id`, `session_id`, `start_url`, `goal`, `max_steps`, `output_file` |
| **Extracted Item Record** | Worker | Validator / `data/results.jsonl` | [`schemas/output.schema.json`](../schemas/output.schema.json) | Requires `source_url`, `extracted_at`, `raw_evidence` |
| **Frontier State** | Orchestrator / Runner | Next Wave | `data/frontier.jsonl` (gitignored) | Tracks `pending \| running \| done \| blocked \| stalled` targets |

---

## Gotchas & Pitfalls

- **`agent-browser` session collision:** Parallel workers sharing the default global session overwrite each other's tabs. Always pass `--session "$SESSION"` on every invocation and close it in teardown (`agent-browser --session "$SESSION" close`).
- **Linux `AF_UNIX` socket path limit:** Chromium `SingletonSocket` fails if `TMPDIR` exceeds 40 characters. Keep `TMPDIR=/tmp` when launching `agent-browser` daemons.
- **Browser concurrency ceiling:** Each Chromium daemon uses substantial RAM. Cap parallel browser workers at `3–5` and enforce max `1` browser worker per domain to prevent `429` throttling.
- **Guaranteed teardown:** Low-cost worker models may stop on turn limits before running `close`. The orchestrator or wrapper script must sweep/close worker `--session` IDs after each worker returns.

---

## Deliberate Technical Debt

| Debt | Rationale | Revisit When |
|---|---|---|
| | | |
