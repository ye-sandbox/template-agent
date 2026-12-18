# Tooling & Harness Matrix (Agnostic)

> Choose the lowest-cost tool tier capable of extracting the target page. This matrix is harness-agnostic and maps cleanly to T3 Code, Codex, Antigravity, Maestri, or custom scripts.

---

## 1. Extraction Tool Ladder (Cheapest First)

| Tier | Tool / Mechanism | When to Use | Mandatory Guardrails |
| :---: | :--- | :--- | :--- |
| **1** | **Discovery / Scouter (`search_web` / sitemaps / `robots.txt`)** | Discovering candidate domains, places, or seed URLs inside `.agent/SCOPE.md`. | Scouters run first when `queue.pending` is empty; enqueue normalized candidates via `queue_enqueue`. |
| **2** | **Lightweight HTTP (`curl` / `httpx` / `fetch`)** | Static HTML (SSR), RSS/XML sitemaps, PDFs, or clean public JSON APIs. | 10x faster and cheaper than Chromium; prefer whenever content exists in initial HTML or known XHR endpoints. |
| **3** | **Semantic Browser (`agent-browser`)** | SPAs (React/Next/Vue), JS-rendered listings, interactive filters, pagination clicks, infinite scroll. | Isolated `--session "$SESSION"`; `snapshot -i -c` + `batch --bail` (no per-turn screenshots); `TMPDIR=/tmp`; mandatory `close`. |
| **4** | **XHR Shortcut (`agent-browser network requests`)** | Heavy JS sites whose data arrives via background `Fetch/XHR` JSON calls. | Inspect `network requests --type xhr,fetch` once on page 1; if a clean public JSON API is revealed, downgrade remaining pages to Tier 2. |

---

## 2. `agent-browser` Standard Pattern

```bash
export TMPDIR=/tmp
SESSION="harvester-${TASK_ID}"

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

## 3. Queue & State Coordination (`scripts/harvester_mcp.py`)

Parallel Scouters and Harvesters should NEVER edit shared JSONL files directly (race conditions and duplicate domain hits). Use the zero-dependency Python stdlib MCP stdio server [`scripts/harvester_mcp.py`](../scripts/harvester_mcp.py) backed by SQLite WAL (`data/harvester.db`):

| MCP Tool | Primary Caller | Responsibility |
| :--- | :--- | :--- |
| `queue_enqueue` | Scouter / Orchestrator | Canonicalizes URLs, deduplicates, skips blocked domains, inserts `pending` items |
| `queue_claim` | Harvester (`http` / `browser`) | Atomically claims 1 `pending` item with per-domain concurrency lock and lease TTL |
| `results_submit` | Harvester | Validates records against `schemas/output.schema.json` and stores unique items |
| `queue_release` | Harvester | Marks `done`, `partial`, `needs_browser`, `stalled`, `error`, or `blocked` (locks domain) |
| `queue_status` | Orchestrator / Scouter | Returns compact counts, blocked domains, coverage, and `recommended_phase` |
| `export_report` | Orchestrator | Exports `data/results.jsonl`, `data/results.json`, or `data/report.md` |

### Registering the MCP Server (Any Harness)

```json
{
  "mcpServers": {
    "harvester-queue": {
      "command": "python3",
      "args": ["scripts/harvester_mcp.py", "--root", "."]
    }
  }
}
```

- **T3 Code:** Register via `t3_mcp_server_update` (command `python3`, args `["scripts/harvester_mcp.py", "--root", "."]`).
- **Codex / Claude Code / Antigravity / Maestri:** Add the `harvester-queue` stdio entry above in the harness MCP configuration.
- **No-MCP Fallback:** Workers fall back to task packets + `data/workers/<task_id>.jsonl` consolidated deterministically by the Orchestrator.

---

## 4. Harness-Agnostic Orchestration Mapping

| Concept | T3 Code | Codex / Claude / Antigravity | Maestri / Custom Script (Python/Node) |
| :--- | :--- | :--- | :--- |
| **Orchestrator (Intermediate Tier)** | Parent thread or workflow (`orchestrator.md`) | Main agent session (`orchestrator.md`) | Loop driver calling intermediate model API |
| **Scouters (Discovery, Low-Cost)** | `delegate_task` / native subagent (`scouter.md`) | Subagents (`scouter.md`) | Discovery worker pool calling `queue_enqueue` |
| **Harvesters (Extraction, Low-Cost)** | `delegate_task` / native subagent (`worker-*.md`) | Subagents (`spawn_agent` / `Agent` / `invoke_subagent`) | Worker pool (`asyncio.Semaphore` / `p-limit`) |
| **Concurrency Cap** | Dispatch at most `3–5` browser workers per batch | Limit parallel browser subagents to `3–5` | Bounded semaphore (`max_concurrent_browsers`) |
| **Persistent State** | `data/harvester.db` via `harvester-queue` MCP | Same SQLite MCP (or `data/workers/*.jsonl`) | Same SQLite DB or MCP stdio client |
| **Session Cleanup** | Verify `agent-browser --session "$SESSION" close` after each batch | Teardown check after subagents return | `try / finally` closing `--session` in runner |
