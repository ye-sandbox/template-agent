# Harvester Starter Kit

Harness-agnostic multi-agent web scraping framework pairing an intermediate Orchestrator with low-cost browser/HTTP workers (`agent-browser`), strict scope caps, and grounded JSON output contracts.

**[English](README.md)** | **[Português (Brasil)](README.pt-br.md)**

[![CI](https://github.com/ye-sandbox/template-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/ye-sandbox/template-agent/actions)
[![Starter: Harvester](https://img.shields.io/badge/Starter-Harvester-teal.svg)]()
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

---

## Overview

`harvester` provides a lightweight, orchestrator-agnostic scaffold (compatible with **T3 Code**, **Codex**, **Antigravity**, **Maestri**, or custom Python/Node runners) for goal-driven scraping across heterogeneous websites:

- **Tiered Model Cost Control:** An intermediate-tier Orchestrator plans waves, controls budgets, and validates coverage; low-cost workers (e.g., Luna / Haiku) execute narrow single-target extractions.
- **Tool Cost Ladder (`.agent/TOOLS.md`):** Prioritizes search/sitemaps and lightweight HTTP before launching `agent-browser` (`snapshot -i -c`, `diff snapshot`, `batch --bail`, and XHR shortcuts).
- **Hard Exhaustion Caps (`.agent/SCOPE.md`):** Prevents runaway loops with `max_waves`, `max_workers_per_wave`, `max_concurrent_browsers`, `max_steps_per_worker`, and diminishing-return stops.
- **Anti-Ban & Session Isolation:** Enforces per-worker `--session`, mandatory `close` teardown, max 1 browser worker per domain, and immediate circuit breakers on CAPTCHAs or consecutive `401`/`403`/`429` responses.
- **Grounded Evidence Contract (`schemas/output.schema.json`):** Every extracted record must include `source_url`, `extracted_at`, and verbatim `raw_evidence`.

## Architecture

```mermaid
flowchart TD
    Scope[".agent/SCOPE.md + schemas/output.schema.json"] --> Orch["Orchestrator (Intermediate Tier)"]
    Orch -->|"1. Partition by domain/target"| Frontier["data/frontier.jsonl"]
    Frontier -->|"Static / SSR / API"| HttpWorker["HTTP Worker (Low-Cost Tier)"]
    Frontier -->|"JS / SPA / Interactive"| BrowserWorker["Browser Worker (Low-Cost Tier + agent-browser)"]
    HttpWorker -->|"JSONL"| Validate["Schema Validation & Dedup"]
    BrowserWorker -->|"JSONL + close --session"| Validate
    Validate --> Results["data/results.jsonl"]
    Results -->|"Coverage check / Next wave or Stop"| Orch
```

### Directory Structure

```text
├── AGENTS.md                                  # Multi-agent scraping constitution & safety guardrails
├── init.sh                                    # Scaffolding script for new harvester repositories
├── .env.example                               # Clean environment template
├── .gitignore                                 # Ignores .env, data/, *.har, cookies, and scratch files
├── schemas/
│   └── output.schema.json                     # Grounded JSON Schema contract for extracted items
├── tests/
│   └── smoke.sh                               # Zero-dependency contract & schema smoke test
├── docs/adr/decisions.md                      # Architectural Decision Records (ADR log)
└── .agent/
    ├── SCOPE.md                               # Project targets, goals, and hard exhaustion caps
    ├── TOOLS.md                               # Extraction tool ladder & harness mapping
    ├── TASK.md                                # Roadmap and active task checklist
    ├── NOTES.md                               # Active runtime contracts and browser gotchas
    ├── ARCHIVE.md                             # Archived task history
    ├── prompts/
    │   ├── orchestrator.md                    # Prompt template for the Orchestrator role
    │   ├── worker-browser.md                  # Prompt template for agent-browser workers
    │   └── worker-http.md                     # Prompt template for lightweight HTTP workers
    └── skills/
        └── agentic-scraping/SKILL.md          # Hermetic wave execution & teardown playbook
```

## Quickstart

```bash
curl -fsSL https://raw.githubusercontent.com/ye-sandbox/template-agent/harvester/init.sh | bash -s -- my-harvester-project
cd my-harvester-project
./tests/smoke.sh
```
