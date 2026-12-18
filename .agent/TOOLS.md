# Tooling & Harness Matrix (Agnostic)

> Choose the lowest-cost tool tier capable of extracting the target page. This matrix is harness-agnostic and maps cleanly to T3 Code, Codex, Antigravity, Maestri, or custom scripts.

---

## 1. Extraction Tool Ladder (Cheapest First)

| Tier | Tool / Mechanism | When to Use | Mandatory Guardrails |
| :---: | :--- | :--- | :--- |
| **1** | **Discovery (`search_web` / sitemaps / `robots.txt`)** | Discovering candidate domains, places, or seed URLs inside `.agent/SCOPE.md`. | Orchestrator or dedicated discovery step only; seed `data/frontier.jsonl` before launching browser workers. |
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

## 3. Harness-Agnostic Orchestration Mapping

| Concept | T3 Code | Codex / Claude / Antigravity | Maestri / Custom Script (Python/Node) |
| :--- | :--- | :--- | :--- |
| **Orchestrator (Intermediate Tier)** | Parent thread or workflow (`orchestrator.md`) | Main agent session (`orchestrator.md`) | Loop driver calling intermediate model API |
| **Workers (Low-Cost Tier, e.g. Luna/Haiku)** | `delegate_task` / native subagent with `worker-*.md` | Subagents (`spawn_agent` / `Agent` / `invoke_subagent`) | Worker pool (`asyncio.Semaphore` / `p-limit`) |
| **Concurrency Cap** | Dispatch at most `3–5` browser workers per batch | Limit parallel browser subagents to `3–5` | Bounded semaphore (`max_concurrent_browsers`) |
| **Persistent State** | `data/frontier.jsonl` + `data/results.jsonl` | Same JSONL files on disk | Same JSONL files or SQLite on disk |
| **Session Cleanup** | Verify `agent-browser --session "$SESSION" close` after each batch | Teardown check after subagents return | `try / finally` closing `--session` in runner |
