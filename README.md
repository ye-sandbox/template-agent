# Harvester Starter Kit

Harness-agnostic multi-agent web scraping framework pairing an intermediate **Orchestrator** with low-cost **Scouters** (discovery), **Harvesters** (`agent-browser` / HTTP), and a dedicated **Curator** (cross-site dedup & analytical synthesis), coordinated via a zero-dependency SQLite **MCP queue & telemetry server**.

**[English](README.md)** | **[Português (Brasil)](README.pt-br.md)**

[![CI](https://github.com/ye-sandbox/template-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/ye-sandbox/template-agent/actions)
[![Starter: Harvester](https://img.shields.io/badge/Starter-Harvester-teal.svg)]()
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

---

## Overview

`harvester` provides a lightweight, orchestrator-agnostic scaffold (compatible with **T3 Code**, **Codex**, **Antigravity**, **Maestri**, or custom Python/Node runners) for goal-driven scraping across heterogeneous websites:

- **Three-Phase Role Separation:**
  1. **Scouters (`.agent/prompts/scouter.md`):** Discover candidate URLs when targets are unknown, skipping queries already recorded in `scout_queries`.
  2. **Harvesters (`.agent/prompts/worker-{http,browser}.md`):** Consume the queue atomically (`1 task` per worker invocation), draining HTTP/auto before launching isolated `agent-browser` sessions (`--session`) or downgrading discovered JSON APIs via `queue_update_tier`.
  3. **Curator (`.agent/prompts/curator.md`):** Triggered post-scraping when `unique_results >= curator_volume_threshold` to deduplicate cross-site entities (`data/curated.{jsonl,csv}`) and write `data/summary.md` via paginated `results_page` reads.
- **Zero-Dependency MCP Queue & Telemetry (`scripts/harvester_mcp.py`):** Stdlib Python + SQLite WAL stdio server providing `wave_start`/`wave_finish`, `queue_enqueue`, `queue_update_tier`, `queue_claim` (per-domain locks + lease TTL), `results_submit`, `queue_release`, `queue_status` (`claimable_domains`, `pending_by_tier`), `results_page`, and `export_report` (`jsonl`, `json`, `csv`, `markdown`, `metrics`).
- **Precision Campaign Telemetry (`data/metrics.json` & `data/report.md`):** Tracks per-wave `yield_pct`, per-tier outcomes and `p50`/`p95` latencies, `needs_browser` escalation rate, `empty_claim` waste rate, schema rejection rate, and per-field `data.*` fill rates.
- **Hard Exhaustion Caps (`.agent/SCOPE.md`):** Prevents runaway loops with `scout_target_queue_size`, `max_waves`, `max_workers_per_wave`, `max_concurrent_browsers`, `max_steps_per_worker`, `min_new_yield_pct`, and `curator_volume_threshold`.
- **Grounded Evidence Contract (`schemas/output.schema.json`):** Every extracted record must include `source_url`, `extracted_at`, and verbatim `raw_evidence`.

## Architecture

```mermaid
flowchart TD
    Scope[".agent/SCOPE.md + schemas/output.schema.json"] --> Orch["Orchestrator (Intermediate Tier)"]
    Orch -->|"Phase 1: wave_start('scout')"| Scouters["Scouters (Discovery)"]
    Scouters -->|"queue_enqueue"| MCP["harvester-queue MCP (SQLite WAL + Locks + Telemetry)"]
    Orch -->|"Phase 2: wave_start('harvest')"| Harvesters["Harvesters (HTTP / agent-browser)"]
    MCP <-->|"queue_claim / results_submit / queue_release"| Harvesters
    Orch -->|"Phase 3: export_report(jsonl, csv, markdown, metrics)"| Data["data/results.*, data/report.md, data/metrics.json"]
    Orch -->|"unique_results >= curator_volume_threshold"| Curator["Curator (.agent/prompts/curator.md)"]
    MCP -->|"results_page(include_raw_evidence=false)"| Curator
    Curator --> Curated["data/curated.{jsonl,csv} + data/summary.md"]
```

### Directory Structure

```text
├── AGENTS.md                                  # Multi-agent scraping constitution & safety guardrails
├── init.sh                                    # Scaffolding script for new harvester repositories
├── .env.example                               # Clean environment template
├── .gitignore                                 # Ignores .env, data/, *.har, cookies, and scratch files
├── scripts/
│   ├── harvester_mcp.py                       # Zero-dependency SQLite WAL MCP queue & telemetry server
│   └── html_to_md.py                          # Zero-dependency HTML-to-Markdown converter (+ local CLI auto-dispatch)
├── schemas/
│   └── output.schema.json                     # Grounded JSON Schema contract for extracted items
├── tests/
│   └── smoke.sh                               # Contract, schema & MCP stdio E2E smoke test
├── docs/adr/decisions.md                      # Architectural Decision Records (ADR log)
└── .agent/
    ├── SCOPE.md                               # Project targets, goals, and hard exhaustion caps
    ├── TOOLS.md                               # Extraction tool ladder, MCP registration & harness map
    ├── TASK.md                                # Roadmap and active task checklist
    ├── NOTES.md                               # Active runtime contracts and browser gotchas
    ├── ARCHIVE.md                             # Archived task history
    ├── prompts/
    │   ├── orchestrator.md                    # Prompt template for the Orchestrator role
    │   ├── scouter.md                         # Prompt template for Phase 1 Scouters
    │   ├── worker-browser.md                  # Prompt template for agent-browser Harvesters
    │   ├── worker-http.md                     # Prompt template for lightweight HTTP Harvesters
    │   └── curator.md                         # Prompt template for Phase 3 Curator & Synthesizer
    └── skills/
        └── agentic-scraping/SKILL.md          # Hermetic wave execution & teardown playbook
```

## Quickstart

```bash
curl -fsSL https://raw.githubusercontent.com/ye-sandbox/template-agent/harvester/init.sh | bash -s -- my-harvester-project
cd my-harvester-project
./tests/smoke.sh
```
