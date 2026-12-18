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

## 2. Wave Execution Lifecycle

```text
[SCOPE.md + frontier.jsonl]
         │
         ▼
1. Orchestrator Plans Wave (partition by domain/place; pick HTTP vs Browser)
         │
         ▼
2. Dispatch Bounded Workers (<= 3-5 browsers, <= 1 browser per domain)
         │
         ├──► Worker extracts -> appends data/workers/<task_id>.jsonl
         └──► Mandatory teardown: agent-browser --session "$SESSION" close
         │
         ▼
3. Deterministic Validation & Dedup -> merge valid items into data/results.jsonl
         │
         ▼
4. Orchestrator Evaluates Goals & Budget -> Stop OR Plan Next Wave
```

### Step 1: Partitioning & Frontier Management
- Maintain `data/frontier.jsonl` as the external source of truth (`{"url":"...","domain":"...","status":"pending|running|done|blocked|stalled","task_id":"..."}`).
- Never rely on an LLM's context window to remember visited URLs.
- Partition tasks by **domain** or **location/category**, assigning at most **1 concurrent browser worker per domain**.

### Step 2: Worker Execution Rules
- Start with Tier 2 (HTTP/fetch) whenever the page is static SSR or an API endpoint is known.
- When using `agent-browser`:
  - Always derive a unique `--session "harvester-${TASK_ID}"`.
  - Use `snapshot -i -c`, `diff snapshot -i -c`, and `batch ... --bail`.
  - Avoid screenshots during extraction (expensive in vision tokens and slow).
  - Run `network requests --type xhr,fetch` once on the first listing page; if a clean public JSON API exists, switch remaining pagination to HTTP.
- Append extracted records incrementally to `data/workers/${TASK_ID}.jsonl` so partial progress survives turn-limit stops.

### Step 3: Validation, Deduplication & Teardown
After workers finish a wave:
1. Sweep any leftover worker sessions (`agent-browser --session "$SESSION" close || true`).
2. Validate every line in `data/workers/*.jsonl` against `schemas/output.schema.json`. Discard/quarantine malformed entries without inventing missing fields.
3. Deduplicate by the unique key declared in `.agent/SCOPE.md` before appending to `data/results.jsonl`.
4. Update `data/frontier.jsonl` statuses (`done`, `blocked`, `stalled`).

### Step 4: Stop Criteria Evaluation
Halt immediately when any condition holds:
- Primary and coverage goals in `.agent/SCOPE.md` are met.
- Any hard cap (`max_waves`, total worker budget) is exhausted.
- Two consecutive waves yield `< min_new_yield_pct` new unique records (diminishing returns).

## 3. Fail-Stop & Anti-Ban Rules

- **CAPTCHA / Login / Anti-Bot Gate:** Stop immediately and return `status: "blocked"`. Never attempt to solve or bypass anti-bot challenges.
- **HTTP `401` / `403` / `429`:** Halt after 2 consecutive error responses on the same domain; mark domain `blocked` or increase pacing before any retry.
- **Stalled Browser Loop:** Halt after 2 consecutive actions producing identical snapshots (`status: "stalled"`) and return partial findings.
