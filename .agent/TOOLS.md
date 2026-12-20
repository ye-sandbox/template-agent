# Tooling & Harness Matrix (Agnostic)

> Choose the lowest-cost tool tier capable of extracting the target page. This matrix is harness-agnostic and maps cleanly to T3 Code, Codex, Antigravity, Maestri, or custom scripts.

---

## 1. Extraction Tool Ladder (Cheapest First)

| Tier | Tool / Mechanism | When to Use | Mandatory Guardrails |
| :---: | :--- | :--- | :--- |
| **1** | **Discovery / Scouter (`search_web` / sitemaps / `robots.txt`)** | Discovering candidate domains, places, or seed URLs inside `.agent/SCOPE.md`. | Scouters run first when `queue.pending` is empty; enqueue normalized candidates via `queue_enqueue` and check `recent_queries` to avoid duplicate searches. |
| **2** | **Lightweight HTTP (`curl` / `httpx` + HTML→Markdown)** | Static HTML (SSR), RSS/XML sitemaps, PDFs, or clean public JSON APIs. | 10x faster and cheaper than Chromium; pipe HTML through `scripts/html_to_md.py` (or `trafilatura`/`markitdown`/`defuddle`) so raw HTML never enters LLM context, after checking SPA/anti-bot markers. |
| **3** | **Semantic Browser (`agent-browser`)** | SPAs (React/Next/Vue), JS-rendered listings, interactive filters, pagination clicks, infinite scroll. | Isolated `--session "$SESSION"`; `snapshot -i -c` + `batch --bail` (no per-turn screenshots); `TMPDIR=/tmp`; mandatory `close`. |
| **4** | **XHR Shortcut (`agent-browser network requests`)** | Heavy JS sites whose data arrives via background `Fetch/XHR` JSON calls. | Inspect `network requests --type xhr,fetch` once on page 1; if a clean public JSON API is revealed, call `queue_update_tier(domain=..., tier_hint="http", discovered_api=...)` to downgrade remaining pages to Tier 2. |

---

## 2. `agent-browser` Standard Pattern

```bash
export TMPDIR=/tmp
SESSION="harvester-${WORKER_ID}"

agent-browser --session "$SESSION" open "$START_URL"
agent-browser --session "$SESSION" snapshot -i -c

# Combine interactions + waits + delta snapshot in a single turn:
agent-browser --session "$SESSION" batch \
  "click @e4" \
  "wait 500" \
  "diff snapshot -i -c" --bail

# Optional: check if page loads structured JSON via XHR/fetch:
agent-browser --session "$SESSION" network requests --type xhr,fetch

# Mandatory teardown (also run by orchestrator/runner on worker failure):
agent-browser --session "$SESSION" close
```

---

## 2b. HTML-to-Markdown Conversion (Tier 2 Token Savings)

Never paste raw HTML into low-cost worker contexts. Pipe HTTP responses through [`scripts/html_to_md.py`](../scripts/html_to_md.py) in the shell so battle-tested converters strip boilerplate (and raw HTML never enters LLM context):

```bash
curl -fsSL "$URL" | python3 scripts/html_to_md.py --base-url "$URL" --json-ld --allow-runners --max-chars 24000
```

- **Ready-Made Local Tools First (Recommended in Task `[00.1]`):** Established converters handle messy real-world `<div>`-soup, cookie banners, and broken tags far better than a minimal parser. Install one locally (`uv tool install trafilatura`, `uv tool install markitdown`, or `npm i -g defuddle`), or pass `--allow-runners` to dispatch via `uvx` / `npx` (`uvx trafilatura`, `uvx markitdown`, `npx -y defuddle`).
- **Offline Stdlib Fallback:** When no ready-made tool is installed (or `--allow-runners` is omitted offline), `scripts/html_to_md.py` falls back cleanly to its zero-dependency Python `HTMLParser` (`--engine stdlib`) so bootstrap and CI smoke tests remain portable.
- **Ordering Invariant:** Always inspect raw HTML/status first for `401`/`403`/`429`, CAPTCHA gates, and empty JS shells (`<div id="root"></div>`, `<div id="__next"></div>`), and pass `--json-ld` when structured `application/ld+json` metadata may be present. Avoid sending sensitive or authenticated URLs to third-party web reader APIs unless explicitly allowed in `.agent/SCOPE.md`.

---

## 3. Queue, Telemetry & State Coordination (`scripts/harvester_mcp.py`)

Parallel Scouters and Harvesters should NEVER edit shared JSONL files directly (race conditions and duplicate domain hits). Use the zero-dependency Python stdlib MCP stdio server [`scripts/harvester_mcp.py`](../scripts/harvester_mcp.py) backed by SQLite WAL (`data/harvester.db`):

| MCP Tool | Primary Caller | Responsibility |
| :--- | :--- | :--- |
| `wave_start` / `wave_finish` | Orchestrator | Persists wave number, phase, `workers_dispatched`, `new_results`, and `yield_pct` across sessions |
| `queue_enqueue` | Scouter / Harvester / Orchestrator | Canonicalizes URLs, deduplicates, skips blocked domains, records `scout_queries`, inserts `pending` items |
| `queue_update_tier` | Browser Harvester / Orchestrator | Downgrades pending domain URLs to `http` (recording `discovered_api`) when an XHR/JSON API is found |
| `queue_claim` | Harvester (`http` / `browser` / `browser_only`) | Atomically claims 1 `pending` item with per-domain lock, lease TTL, optional global `max_active_leases` / `max_concurrent_browsers` caps, and `empty_claim` telemetry |
| `results_submit` | Harvester | Validates records against `schemas/output.schema.json` (structure/provenance only) and stores unique items + rejection telemetry |
| `queue_release` | Harvester | Releases lease, records `duration_ms` telemetry, handles `needs_browser` re-queue, optional `http_status` circuit-breaker update, and `blocked` domain lock |
| `record_fetch_status` | Harvester / Executor | Reports an observed HTTP status (`401`/`403`/`429` increment shared per-domain breaker; `2xx` resets; `3xx` redirects do not block) |
| `queue_status` | Orchestrator / Scouter | Returns queue counts, `pending_by_tier`, `claimable_domains`, wave history, `recent_queries`, `limits`, and `metrics_summary` |
| `results_page` | Curator | Reads paginated extracted records (`include_raw_evidence=false` by default) to save tokens during curation |
| `export_report` | Orchestrator | Exports `data/results.jsonl`, `data/results.json`, `data/results.csv`, `data/report.md`, and `data/metrics.json` |

### Registering the MCP Server (Any Harness)

```json
{
  "mcpServers": {
    "harvester-queue": {
      "command": "python3",
      "args": ["scripts/harvester_mcp.py", "--root", ".", "--db", "data/harvester.db"]
    }
  }
}
```

- **Optional Enforced Caps & Campaign Isolation:** Pass CLI flags (or env vars) to enforce coordination caps without hardcoding them in code:
  - `--db data/<campaign>.db` (`HARVESTER_DB`): isolate pilots or distinct campaigns so results and `max_waves` never collide with prior runs.
  - `--max-waves N` (`HARVESTER_MAX_WAVES`): hard cap on total waves in this DB (default: unlimited, preventing unexpected lockouts on pre-existing DBs).
  - `--max-concurrent-browsers N` (`HARVESTER_MAX_CONCURRENT_BROWSERS`): global cap on concurrent running browser leases (default: unlimited).
  - `--max-active-leases N` (`HARVESTER_MAX_ACTIVE_LEASES`): global cap on concurrent running leases across all tiers (default: unlimited).
  - `--block-after-http-errors N` (`HARVESTER_BLOCK_AFTER_HTTP_ERRORS`): consecutive reported `401`/`403`/`429` responses before blocking a domain (default: `2`; use `1` for strict pilots).
- **Queue vs. Executor Enforcement Boundary:** `harvester_mcp.py` cannot observe HTTP requests, clicks, or redirects performed outside MCP. Executors/workers MUST enforce `max_steps_per_worker`, pacing, and redirect handling (`3xx` / `302` redirects are NOT blocks and do not count toward the circuit breaker), and report observed HTTP status codes via `record_fetch_status` or `queue_release(..., http_status=...)`.
- **T3 Code:** Register via `t3_mcp_server_update` (command `python3`, args `["scripts/harvester_mcp.py", "--root", "."]`).
- **Codex / Claude Code / Antigravity / Maestri:** Add the `harvester-queue` stdio entry above in the harness MCP configuration.
- **No-MCP Fallback:** Harvesters fall back to explicit task packets + `data/workers/<worker_id>.jsonl` consolidated deterministically by the Orchestrator.

---

## 4. Harness-Agnostic Orchestration Mapping

| Concept | T3 Code | Codex / Claude / Antigravity | Maestri / Custom Script (Python/Node) |
| :--- | :--- | :--- | :--- |
| **Orchestrator (Intermediate Tier)** | Parent thread or workflow (`orchestrator.md`) | Main agent session (`orchestrator.md`) | Loop driver calling intermediate model API |
| **Scouters (Discovery, Low-Cost)** | `delegate_task` / native subagent (`scouter.md`) | Subagents (`scouter.md`) | Discovery worker pool calling `queue_enqueue` |
| **Harvesters (Extraction, Low-Cost)** | `delegate_task` / native subagent (`worker-*.md`) | Subagents (`spawn_agent` / `Agent` / `invoke_subagent`) | Worker pool (`asyncio.Semaphore` / `p-limit`) |
| **Curator (Post-Scraping, Low/Mid Tier)** | `delegate_task` / native subagent (`curator.md`) | Subagent (`curator.md`) | Post-processing step calling `results_page` + `metrics.json` |
| **Concurrency Cap** | Dispatch at most `min(max_workers_per_wave, claimable_domains)` | Limit parallel browser subagents to `3–5` | Bounded semaphore (`max_concurrent_browsers`) |
| **Persistent State** | `data/harvester.db` via `harvester-queue` MCP | Same SQLite MCP (or `data/workers/*.jsonl`) | Same SQLite DB or MCP stdio client |
| **Session Cleanup** | Verify `agent-browser --session "$SESSION" close` after each batch | Teardown check after subagents return | `try / finally` closing `--session` in runner |
