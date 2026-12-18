---
name: agentic-scraping
description: Harness-agnostic multi-agent web harvesting workflow pairing an intermediate Orchestrator with low-cost browser/HTTP workers using agent-browser, strict frontier deduplication, JSONL persistence, and anti-ban circuit breakers.
---

# Agentic Scraping Playbook (`harvester`)

Coordinate multi-wave web extraction across heterogeneous sites without burning tokens on raw HTML/screenshots, leaking browser daemons, or triggering IP bans.

## 1. Pre-Flight Checklist

Before launching Wave 1:
1. Verify `.agent/SCOPE.md` defines **Objective**, **Allowed/Forbidden Sources**, **Goals**, and **Hard Budget Caps**.
2. Verify `schemas/output.schema.json` matches the target data contract (`source_url`, `extracted_at`, `raw_evidence` required).
3. If browser extraction is needed, verify `agent-browser --version`, `agent-browser doctor`, and `TMPDIR` length (`<= 40` chars, e.g., `/tmp`).
4. Ensure `data/` exists (`mkdir -p data`) and is gitignored.

## 2. Two-Phase Execution Lifecycle (Scouters $\rightarrow$ Harvesters)

```text
[.agent/SCOPE.md + queue_status()]
         │
         ├──► Phase 1 (when seeds unknown / queue.pending < scout_target_queue_size):
         │      Dispatch Scouters (.agent/prompts/scouter.md)
         │      └─► Search/discover sites -> queue_enqueue() until queue ready
         │
         ▼
         Phase 2 (consume queue via scripts/harvester_mcp.py):
         Dispatch Bounded Harvesters (<= 3-5 browsers, <= 1 browser per domain)
         │
         ├──► queue_claim(worker_id, tier) -> atomic domain-locked lease
         ├──► Extract (HTTP/XHR or isolated agent-browser --session)
         ├──► results_submit(task_id, records) -> schema validation + dedup
         ├──► queue_release(task_id, status) -> release lock / block domain
         └──► Mandatory browser teardown: agent-browser --session "$SESSION" close
         │
         ▼
[Orchestrator inspects queue_status() -> Stop, Re-Scout, or Export Report]
```

### Step 1: Scouting Phase (When Sites Are Unknown)
- Check `queue_status()`. If `queue.pending == 0` and no fixed seed list was supplied in `.agent/SCOPE.md`, dispatch Scouters first.
- Scouters discover candidate domains/directories via search/sitemaps and populate the queue via `queue_enqueue` until `queue.pending >= scout_target_queue_size`.
- Never mix full data extraction into Scouters unless explicitly requested; keep discovery fast and cheap.

### Step 2: Harvesting Phase (Atomic Queue Consumption)
- Harvesters pull work exclusively via `queue_claim(worker_id, tier)` (or task packets in No-MCP mode), which guarantees **at most 1 running worker per domain** and automatic lease recovery if a worker crashes.
- Start with Tier 2 (HTTP/fetch) whenever `tier_hint` is `http` or `auto`; if an empty JS shell is detected, release with `status: "needs_browser"` so a browser worker claims it.
- When using `agent-browser`:
  - Always derive a unique `--session "harvester-${TASK_ID}"`.
  - Use `snapshot -i -c`, `diff snapshot -i -c`, and `batch ... --bail`.
  - Avoid screenshots during extraction (expensive in vision tokens and slow).
  - Run `network requests --type xhr,fetch` once on the first listing page; if a clean public JSON API exists, switch remaining pagination to HTTP.
- Submit records incrementally via `results_submit(task_id, records)` so partial progress is validated and persisted before turn-limit stops.

### Step 3: Release, Teardown & Consolidation
After workers finish a wave:
1. Ensure every worker released its task (`queue_release`) and sweep any leftover browser sessions (`agent-browser --session "$SESSION" close || true`).
2. Call `queue_status()` to check `unique_results`, `blocked_domains`, and `recommended_phase`.
3. If goals are not met and `queue.pending == 0`, dispatch a new Scouter wave (if budget remains). Otherwise call `export_report(format="jsonl")` and `export_report(format="markdown")`.

### Step 4: Stop Criteria Evaluation
Halt immediately when any condition holds:
- Primary and coverage goals in `.agent/SCOPE.md` are met.
- Any hard cap (`max_waves`, total worker budget) is exhausted.
- Two consecutive waves yield `< min_new_yield_pct` new unique records (diminishing returns).

## 3. Fail-Stop & Anti-Ban Rules

- **CAPTCHA / Login / Anti-Bot Gate:** Stop immediately and return `status: "blocked"`. Never attempt to solve or bypass anti-bot challenges.
- **HTTP `401` / `403` / `429`:** Halt after 2 consecutive error responses on the same domain; mark domain `blocked` or increase pacing before any retry.
- **Stalled Browser Loop:** Halt after 2 consecutive actions producing identical snapshots (`status: "stalled"`) and return partial findings.
