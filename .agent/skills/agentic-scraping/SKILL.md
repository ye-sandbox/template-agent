---
name: agentic-scraping
description: Harness-agnostic multi-agent web harvesting workflow pairing an intermediate Orchestrator with low-cost Scouters, Harvesters (HTTP/browser), and a dedicated Curator using SQLite MCP coordination, precision metrics, and anti-ban circuit breakers.
---

# Agentic Scraping Playbook (`harvester`)

Coordinate multi-wave web extraction across heterogeneous sites without burning tokens on raw HTML/screenshots, leaking browser daemons, or triggering IP bans.

## 1. Pre-Flight Checklist

Before launching Wave 1:
1. Verify `.agent/SCOPE.md` defines **Objective**, **Allowed/Forbidden Sources**, **Goals**, **Hard Budget Caps** (including `curator_volume_threshold`), and **Cross-Site Entity Key**.
2. Verify `schemas/output.schema.json` matches the target data contract (`source_url`, `extracted_at`, `raw_evidence` required).
3. If browser extraction is needed, verify `agent-browser --version`, `agent-browser doctor`, and `TMPDIR` length (`<= 40` chars, e.g., `/tmp`).
4. Ensure `data/` exists (`mkdir -p data`) and is gitignored.

## 2. Three-Phase Execution Lifecycle (Scouters $\rightarrow$ Harvesters $\rightarrow$ Curator)

```text
[.agent/SCOPE.md + queue_status()]
         │
         ├──► Phase 1 (when seeds unknown / queue.pending < scout_target_queue_size):
         │      wave_start("scout") -> Scouters (.agent/prompts/scouter.md)
         │      └─► Search/discover sites (skipping recent_queries) -> queue_enqueue() -> wave_finish()
         │
         ▼
         Phase 2 (consume queue via scripts/harvester_mcp.py):
         wave_start("harvest") -> Bounded Harvesters (<= min(max_workers_per_wave, claimable_domains))
         │
         ├──► queue_claim(worker_id, tier) -> atomic domain-locked lease (drain http/auto before browser)
         ├──► Extract (HTTP/XHR or isolated agent-browser --session; queue_update_tier on JSON API)
         ├──► results_submit(task_id, records) -> schema validation + dedup + telemetry
         ├──► queue_release(task_id, status) -> release lock, latency_ms, or block domain
         └──► Mandatory browser teardown -> wave_finish()
         │
         ▼
         Phase 3 (Deterministic Export + Post-Scraping Curation):
         export_report(jsonl, csv, markdown, metrics) -> data/results.*, data/report.md, data/metrics.json
         └──► Curator (.agent/prompts/curator.md) when unique_results >= curator_volume_threshold
              └─► results_page(include_raw_evidence=false) -> data/curated.{jsonl,csv} + data/summary.md
```

### Step 1: Scouting Phase (When Sites Are Unknown)
- Check `queue_status()`. If `queue.pending == 0` and no fixed seed list was supplied in `.agent/SCOPE.md`, call `wave_start(phase="scout", workers_dispatched=N)` and dispatch Scouters first.
- Pass `recent_queries` from `queue_status()` so Scouters do not repeat prior waves' searches.
- Keep discovery fast and cheap; never mix full extraction into Scouters. Finish with `wave_finish(wave_id)`.

### Step 2: Harvesting Phase (Atomic Queue Consumption)
- Check `claimable_domains` and `pending_by_tier` in `queue_status()`. Never dispatch more workers than `min(max_workers_per_wave, claimable_domains)`, preventing `empty_claim` waste.
- Drain `http` / `auto` items with `worker-http.md` first (piping SSR HTML and RSS/Atom XML through `scripts/html_to_md.py --base-url "$URL" --json-ld --allow-runners` to prefer `trafilatura`/`markitdown`/`defuddle` or native `feed_xml` with stdlib fallback after checking for SPA/anti-bot markers); if running `worker-browser.md` concurrently, pass `tier="browser_only"` so browser workers do not steal cheap `auto` items. Use `max_per_domain=2..3` only on polite public SSR/API hosts, keep `lease_seconds=120`, and release unfinished tasks with `status="requeue"`.
- When `worker-http.md` encounters an empty JS shell, release with `status: "needs_browser"` (automatically flips `tier_hint` to `'browser'`).
- When `worker-browser.md` uses `agent-browser`:
  - Derive `--session "harvester-${WORKER_ID}"`, keep `TMPDIR=/tmp`, use `snapshot -i -c` + `batch --bail`.
  - Run `network requests --type xhr,fetch` once on page 1; if a public JSON API exists, call `queue_update_tier(domain=..., tier_hint="http", discovered_api=...)`.
  - Close the session (`agent-browser --session "harvester-${WORKER_ID}" close`) before exiting.
- Finish every wave with `wave_finish(wave_id)` to persist `new_results` and `yield_pct`.

### Step 3: Export & Post-Scraping Curation (Phase 3)
1. Call `export_report` for `jsonl`, `csv`, `markdown` (`data/report.md`), and `metrics` (`data/metrics.json`).
2. When `unique_results >= curator_volume_threshold` (or cross-site dedup / analytical synthesis is requested), dispatch `.agent/prompts/curator.md` to read `data/metrics.json`, `data/report.md`, and paginated slices via `results_page(include_raw_evidence=false)` to write `data/curated.jsonl`, `data/curated.csv`, and `data/summary.md`.

### Step 4: Stop Criteria Evaluation
Halt harvesting when any condition holds:
- Primary and coverage goals in `.agent/SCOPE.md` are met.
- `waves.completed >= max_waves` or worker budget exhausted.
- Last two completed `harvest` waves each recorded `yield_pct < min_new_yield_pct`.

## 3. Fail-Stop, Anti-Ban & Enforcement Boundary

- **Campaign Isolation:** Use `--db data/<campaign>.db` for pilots or separate campaigns so prior records and `max_waves` do not collide.
- **Queue vs. Executor Boundary:** `scripts/harvester_mcp.py` enforces configured coordination caps (`--max-waves`, `--max-concurrent-browsers`, `--max-active-leases`) and *reported* HTTP statuses. It cannot observe external requests/clicks directly, so executors/workers MUST enforce `max_steps_per_worker`, pacing, and redirect rules, and report observed HTTP statuses (`record_fetch_status` or `queue_release(..., http_status=...)`).
- **CAPTCHA / Login / Anti-Bot Gate:** Stop immediately and return `status: "blocked"`. Never attempt to solve or bypass anti-bot challenges.
- **HTTP `401` / `403` / `429` & `3xx`:** Halt when consecutive error responses on the same domain reach `block_after_http_errors` (default `2`; use `1` for strict pilots) and mark domain `blocked` (`queue_release(..., status="blocked")` or automatic block via `record_fetch_status`). HTTP `3xx` redirects (e.g., `302`) are NOT blocks and do not increment the breaker.
- **Stalled Browser Loop:** Halt after 2 consecutive actions producing identical snapshots (`status: "stalled"`).
- **Schema vs. Semantic Truth:** Automated schema validation verifies structure and provenance only; authorship and claim meaning still require human review before promotion.
