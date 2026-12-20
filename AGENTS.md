# Agent Guidelines and Rules (Harvester — Multi-Agent Scraping)

You are operating in a harness-agnostic multi-agent web harvesting workspace: **[PROJECT_NAME]**.

> **Harvester Rule:** NEVER dispatch scraping waves without a defined `.agent/SCOPE.md` (goals, budget caps, allowed targets) and `schemas/output.schema.json`. NEVER share a global `agent-browser` session across parallel workers.

## 1. Scope & Blast Radius

- **MUTATION BOUNDARY:**
  - All file mutations (creates, edits, deletes) MUST be contained within this project repository by default.
  - Editing files in other repositories is prohibited unless the agent first requests and receives **explicit human permission**, clearly explaining what will be done (target repository, affected files, and rationale).
  - Writing to arbitrary paths outside the project or touching/inspecting host credentials (`~/.ssh`, `~/.aws`, auth tokens, host dotfiles) is strictly forbidden.
- **MUTABLE PATHS:** `.agent/SCOPE.md`, `.agent/TOOLS.md`, `.agent/TASK.md`, `.agent/NOTES.md`, `.agent/ARCHIVE.md`, `.agent/prompts/**`, `scripts/**`, `schemas/**`, `data/**` (gitignored), `docs/adr/decisions.md`, `AGENTS.md`, helper validators.
- **IMMUTABLE PATHS:** `.env`, live cookies/session tokens, `*.har`/`*.pcap` dumps, host dotfiles (`~/.ssh`, `~/.aws`), live target infrastructure (never flood).
- **FORBIDDEN ACTIONS:**
  - `[P0]` MUST NOT share the default global `agent-browser` session across workers; ALWAYS isolate with `--session "$SESSION"` and run `agent-browser --session "$SESSION" close` before exiting.
  - `[P0]` MUST NOT bypass CAPTCHAs, Turnstile, proof-of-work gates, or unauthorized login walls; halt immediately with `status: "blocked"` and escalate.
  - `[P0]` MUST NOT flood targets or assign >1 concurrent browser worker to the same domain; halt on consecutive `401`/`403`/`429` responses at the configured threshold (`--block-after-http-errors`, default `2`; use `1` for strict pilots). HTTP `3xx` redirects (e.g., `302`) are NOT blocks and do not increment the breaker.
  - `[P0]` MUST NOT touch or inspect host credentials (`~/.ssh`, `~/.aws`, auth tokens, host dotfiles) or commit secrets/cookies/PII.
  - `[P0]` MUST NOT push code (`git push` prohibited without explicit human instruction) or run destructive Git commands (`git reset --hard`, `git push --force`, `git clean -fd`).
  - `[P1]` MUST NOT fabricate or extrapolate unprinted fields; record `null` for missing values and attach `source_url` + observed `raw_evidence` to every item. Automated schema validation verifies structure/provenance only — authorship and semantic claims require human review before promotion.
  - `[P1]` MUST NOT create task-specific headings (`## [Task XX.Y]`) in `.agent/NOTES.md`. History lives in `git log` and `.agent/ARCHIVE.md`; architectural decisions append to `docs/adr/decisions.md` (never create `.agent/adr/`).
  - `[P2]` MUST NOT run "until exhaustion" without hard caps (`max_waves`, `max_steps`, `max_concurrent_browsers`) defined in `.agent/SCOPE.md`. Pass `--max-waves`, `--max-concurrent-browsers`, and `--max-active-leases` to `scripts/harvester_mcp.py` for enforced coordination caps; executor/worker code enforces external request step counts, pacing, and redirects.

## 2. Priority Ranking & Precedence

| Priority | Tier | Rules & Invariants |
| :---: | :--- | :--- |
| **`[P0]`** | **Target Safety, Isolation & Anti-Ban** | Session isolation (`--session`), mandatory `close`, zero CAPTCHA/auth bypass, 1 browser per domain, halt on 2 consecutive `401`/`403`/`429`, credential hygiene, `git push` ban. |
| **`[P1]`** | **Evidence & Contract Integrity** | `.agent/SCOPE.md` and `schemas/output.schema.json` enforced before waves; observed `source_url` + `raw_evidence`; frontier deduplication outside LLM context; single ADR diary (`docs/adr/decisions.md`); `NOTES.md` heading ban. |
| **`[P2]`** | **Cost & Token Efficiency** | Orchestrator (intermediate tier) plans/validates; Workers (low-cost tier) extract; `HTTP`/`XHR` before `agent-browser`; `snapshot -i -c` + `batch --bail` over screenshots. |
| **`[P3]`** | **Style & Documentation** | Technical English for agent directives, prompts, and commits; Conventional Commits; zero agent attribution trailers. |

## 3. Modular Context & Hermetic Skills

- **Default Context (Loaded on start):** Read `AGENTS.md`, `.agent/TASK.md`, and `.agent/NOTES.md`.
- **On-Demand Context:**
  - Scope & stop criteria: `.agent/SCOPE.md`
  - Tool selection & harness mapping: `.agent/TOOLS.md`
  - Scraping wave playbook: `.agent/skills/agentic-scraping/SKILL.md`
  - Role prompts: `.agent/prompts/orchestrator.md`, `.agent/prompts/scouter.md`, `.agent/prompts/worker-browser.md`, `.agent/prompts/worker-http.md`, `.agent/prompts/curator.md`
  - MCP queue server: `scripts/harvester_mcp.py`
  - HTML-to-Markdown helper: `scripts/html_to_md.py`
  - Output contract: `schemas/output.schema.json`
  - Architectural decisions: `docs/adr/decisions.md`
  - Platform/runtime gotchas (when present): `.agent/knowledge/<card>.md`
- **Hermetic Skills & Context Contract:** Procedural guidelines and skills must be self-contained within `.agent/skills/` or injected directly into the prompt by the orchestrator. If an external skill is absent locally, do not wander the host filesystem; ask for it to be injected or provisioned locally.

## 4. Mandatory Execution Protocol

### Step 1: Context Inspection
Read `AGENTS.md`, `.agent/TASK.md`, `.agent/NOTES.md`, `.agent/SCOPE.md`, and `.agent/TOOLS.md` before launching workers or editing project contracts.

### Step 2: Select Execution Mode
- **Fast-Path (Ad-Hoc & Operational Requests):** Execute immediately without creating a task in `.agent/TASK.md` for running `./tests/smoke.sh`, validating existing `data/*.jsonl` outputs against `schemas/output.schema.json`, or closing orphaned browser sessions.
- **Plan-First Workflow (Tracked Roadmap Tasks):** Required for defining a new `.agent/SCOPE.md`, changing `schemas/output.schema.json`, modifying prompts, or launching multi-wave harvesting campaigns. Present an action plan detailing target scope, model/tool tiering, budget caps, and expected output, await explicit user approval, then execute the `- [ ]` checklist in `.agent/TASK.md`.

### Step 3: Falsifiable Definition of Done (DoD)
A task MUST NOT be marked complete until all checks pass:
- [ ] Scope & Schema Contract: `.agent/SCOPE.md` and `schemas/output.schema.json` are aligned and valid.
- [ ] Output Verification: collected records in `data/results.jsonl` validate against `schemas/output.schema.json` with `source_url` and non-fabricated evidence.
- [ ] Session Hygiene: all ephemeral `agent-browser` sessions closed cleanly (zero orphaned Chromium daemons).
- [ ] Baseline Smoke & Git Hygiene: `./tests/smoke.sh` and `git diff --check` exit with code 0.
- [ ] Knowledge preservation: record obscure external tool/OS/runtime failures in `.agent/knowledge/` ONLY when genuinely encountered with reproducible symptoms (never record target business logic).
- [ ] Atomic Conventional Commit in Technical English and task logged in `.agent/TASK.md`.

## 5. Fail-Stop Protocol (Circuit Breaker)

Halt a worker immediately (or pause the wave if systemic) upon **2 consecutive failures** of the same root cause (`401`/`403`/`429`, CAPTCHA/anti-bot block, `agent-browser` launch error, or 2 consecutive actions with unchanged snapshots) and escalate with:
```yaml
failure_stage: "discovery | http_fetch | browser_open | browser_snapshot | extraction"
status_code_or_reason: "401 | 403 | 429 | captcha_gate | stalled_snapshot | daemon_error"
target_url: "https://example.com/target"
consecutive_failures: 2
root_cause_analysis: "<technical root cause>"
attempted_fixes:
  - "<attempt 1>"
  - "<attempt 2>"
pending_decision: "mark domain blocked in frontier | switch to XHR/HTTP | human intervention"
```

## 6. Task Lifecycle & Numbering (`[XX.Y]`)

Format: `[Epic].[Sequence]` with two-digit epics. Maintain **one** active task in `.agent/TASK.md`.
- `00.x`: Scope, Schema & Tool Readiness | `01.x`: Pilot Wave & Calibration | `02.x`–`89.x`: Harvesting Waves & Post-Processing | `90.x`: Optimization | `99.x`: Wrap-up & Release (human approval required).

## 7. Harness-Agnostic Orchestration & Validation

- **Role Separation (Scouters, Harvesters, Curator):**
  1. **Phase 1 (Scouters — `.agent/prompts/scouter.md`):** Discover and enqueue candidate URLs via `queue_enqueue` until `scout_target_queue_size` is reached.
  2. **Phase 2 (Harvesters — `worker-http.md` / `worker-browser.md`):** Claim (`1 task` per worker invocation), extract, submit, and release items atomically via `scripts/harvester_mcp.py`.
  3. **Phase 3 (Curator — `.agent/prompts/curator.md`):** After `export_report` materializes `data/results.{jsonl,csv}`, `data/metrics.json`, and `data/report.md`, delegate cross-site entity deduplication (`data/curated.{jsonl,csv}`) and `data/summary.md` synthesis when `unique_results >= curator_volume_threshold`.
- **Model Tiering:** Run the Orchestrator on an intermediate reasoning model and Scouters/Harvesters/Curator on fast/low-cost models (e.g., Haiku/Luna), escalating Curator to an intermediate model only for complex analytical synthesis. Keep queue/wave/metrics/result state in SQLite (`data/harvester.db`) via the MCP server outside LLM memory.
- **Orchestrator Independence:** This template does not lock you to a single agent runtime. Use `.agent/prompts/*.md` and `scripts/harvester_mcp.py` with T3 Code, Codex, Antigravity, Maestri, or a custom Python/Node runner.
- **Baseline smoke test:** `./tests/smoke.sh`

## 8. Git & Commit Standards

- **Atomic Commits:** Never stage `.env`, `data/`, `*.har`, `*.pcap`, or session cookies.
- **Conventional Commits:** `<type>(<scope>): <imperative summary>` in Technical English (`feat`, `fix`, `refactor`, `test`, `chore`, `docs`).
- **No Agent Attribution Trailers:** NEVER append `Co-Authored-By`, `Generated with ...`, or similar AI/agent attribution trailers to commit messages or PR descriptions.
- **Language Invariant:** Author all agent-facing directives, prompts, skills, and logs (`AGENTS.md`, `.agent/*`) in Technical English.
- **Safety:** Local commits allowed when approved; `git push` is prohibited without explicit human authorization.
