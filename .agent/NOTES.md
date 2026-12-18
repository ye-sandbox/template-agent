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
| **Scope & Budget Caps** | Human / Lead | Orchestrator | [`.agent/SCOPE.md`](SCOPE.md) | Defines goals, `scout_target_queue_size`, and hard exhaustion caps |
| **MCP Queue & Telemetry** | Scouters / Harvesters / Curator | SQLite WAL (`data/harvester.db`) | [`scripts/harvester_mcp.py`](../scripts/harvester_mcp.py) | `wave_{start,finish}`, `queue_{enqueue,update_tier,claim,release,status}`, `results_{submit,page}`, `export_report` (`jsonl`/`json`/`csv`/`markdown`/`metrics`) |
| **Post-Scraping Curation** | Curator (`.agent/prompts/curator.md`) | `data/curated.*` + `data/summary.md` | Cross-site entity key in `.agent/SCOPE.md` | Triggered when `unique_results >= curator_volume_threshold` to preserve Orchestrator context |
| **Extracted Item Record** | Harvester Worker | `results_submit` / `export_report` | [`schemas/output.schema.json`](../schemas/output.schema.json) | Requires `source_url`, `extracted_at`, `raw_evidence` |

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
