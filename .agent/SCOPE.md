# Project Harvesting Scope & Goals

> Define boundaries, quantitative targets, and hard exhaustion caps BEFORE launching any Orchestrator wave.

## 1. Objective & Domain

- **Target Topic / Entity:** `[e.g., Public directories of X, product catalogs, regional listings]`
- **Target Geography / Language:** `[e.g., Brazil / PT-BR | Global / EN]`
- **Allowed Sources:**
  - `[e.g., Public business directories, official municipal portals, open sitemaps]`
- **Forbidden Sources & Boundaries:**
  - `[e.g., Login-walled portals, CAPTCHA/Turnstile-protected sites, personal social profiles, PII]`

## 2. Goals & Stop Conditions ("Until Exhaustion" Caps)

Never run open-ended loops without explicit termination bounds:

- **Primary Quantitative Goal:** `[e.g., Collect >= 150 unique valid records]`
- **Coverage Goal:** `[e.g., Cover >= 5 distinct categories or cities]`
- **Hard Budget Caps:**
  - `scout_target_queue_size`: `40` *(minimum queued URLs before switching from Scouters to Harvesters when seeds are not fixed)*
  - `max_waves`: `4`
  - `max_workers_per_wave`: `10`
  - `max_concurrent_browsers`: `3`
  - `max_steps_per_worker`: `20`
  - `lease_seconds`: `300`
  - `min_new_yield_pct`: `5` *(stop early if 2 consecutive waves add < 5% new unique items)*
  - `curator_volume_threshold`: `25` *(delegate Phase 3 dedup & `data/summary.md` to `.agent/prompts/curator.md` when `unique_results >= 25`)*
- **Stop Condition:** Halt immediately when **Primary + Coverage goals** are satisfied, OR any **Hard Budget Cap** is reached, OR `min_new_yield_pct` triggers twice consecutively.

## 3. Deduplication & Evidence Rules

- **Primary Unique Key (Per-Record):** `[e.g., canonical_url | (name + domain)]`
- **Cross-Site Entity Key (Curator Phase 3):** `[e.g., normalized_name + city | tax_id | phone]`
- **Output Contract:** [`schemas/output.schema.json`](../schemas/output.schema.json)
- **Evidence Invariant:** Every record MUST carry `source_url`, `extracted_at` (ISO-8601), and observed `raw_evidence`. Never extrapolate or guess missing attributes (`null` when absent).
