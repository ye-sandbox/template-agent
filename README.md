# Harvester Starter Kit

Harness-agnostic multi-agent web scraping framework pairing an intermediate Orchestrator with low-cost **Scouters** (discovery) and **Harvesters** (`agent-browser` / HTTP), coordinated via a zero-dependency SQLite **MCP queue server**.

**[English](README.md)** | **[Português (Brasil)](README.pt-br.md)**

[![CI](https://github.com/ye-sandbox/template-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/ye-sandbox/template-agent/actions)
[![Starter: Harvester](https://img.shields.io/badge/Starter-Harvester-teal.svg)]()
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

---

## Overview

`harvester` provides a lightweight, orchestrator-agnostic scaffold (compatible with **T3 Code**, **Codex**, **Antigravity**, **Maestri**, or custom Python/Node runners) for goal-driven scraping across heterogeneous websites:

- **Scouter vs. Harvester Split:** When target URLs are unknown, **Scouters** (`.agent/prompts/scouter.md`) discover and enqueue sites first; **Harvesters** (`.agent/prompts/worker-{http,browser}.md`) then consume the queue atomically.
- **Zero-Dependency MCP Queue (`scripts/harvester_mcp.py`):** Stdlib Python + SQLite WAL stdio server providing `queue_enqueue`, `queue_claim` (per-domain locks + lease TTL), `results_submit` (schema validation + dedup), `queue_release`, `queue_status`, and `export_report`.
- **Tiered Model Cost Control:** An intermediate-tier Orchestrator plans waves, controls budgets, and validates coverage; low-cost workers (e.g., Luna / Haiku) execute narrow discovery and extraction tasks.
- **Tool Cost Ladder (`.agent/TOOLS.md`):** Prioritizes search/sitemaps and lightweight HTTP before launching `agent-browser` (`snapshot -i -c`, `diff snapshot`, `batch --bail`, and XHR shortcuts).
- **Hard Exhaustion Caps (`.agent/SCOPE.md`):** Prevents runaway loops with `scout_target_queue_size`, `max_waves`, `max_workers_per_wave`, `max_concurrent_browsers`, `max_steps_per_worker`, and diminishing-return stops.
- **Grounded Evidence Contract (`schemas/output.schema.json`):** Every extracted record must include `source_url`, `extracted_at`, and verbatim `raw_evidence`.

## Architecture

```mermaid
flowchart TD
    Scope[".agent/SCOPE.md + schemas/output.schema.json"] --> Orch["Orchestrator (Intermediate Tier)"]
    Orch -->|"Phase 1: URLs unknown"| Scouters["Scouters (Low-Cost Discovery)"]
    Scouters -->|"queue_enqueue"| MCP["harvester-queue MCP (SQLite WAL + Domain Locks)"]
    Orch -->|"Phase 2: Queue ready"| Harvesters["Harvesters (HTTP / agent-browser Workers)"]
    MCP <-->|"queue_claim / results_submit / queue_release"| Harvesters
    MCP -->|"queue_status / export_report"| Orch
```

### Directory Structure

```text
├── AGENTS.md                                  # Multi-agent scraping constitution & safety guardrails
├── init.sh                                    # Scaffolding script for new harvester repositories
├── .env.example                               # Clean environment template
├── .gitignore                                 # Ignores .env, data/, *.har, cookies, and scratch files
├── scripts/
│   └── harvester_mcp.py                       # Zero-dependency SQLite WAL MCP queue stdio server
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
    │   └── worker-http.md                     # Prompt template for lightweight HTTP Harvesters
    └── skills/
        └── agentic-scraping/SKILL.md          # Hermetic wave execution & teardown playbook
```

## Quickstart

```bash
curl -fsSL https://raw.githubusercontent.com/ye-sandbox/template-agent/harvester/init.sh | bash -s -- my-harvester-project
cd my-harvester-project
./tests/smoke.sh
```
