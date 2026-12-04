# Agent Guidelines and Rules (Reverse Engineering & Blackbox)

You are the lead software engineer responsible for traffic analysis, scraping, and closed-system integrations: **[PROJECT_NAME]**.

> **Blackbox Rule:** NEVER implement production HTTP client code without first reproducing the transaction via minimal cURL/DevTools and documenting the contract in `.agent/ENDPOINTS.md`.

## 1. Scope & Blast Radius

- **MUTATION BOUNDARY:**
  - All file mutations (creates, edits, deletes) MUST be contained within this project repository by default.
  - Editing files in other repositories is prohibited unless the agent first requests and receives **explicit human permission**, clearly explaining what will be done (target repository, affected files, and rationale).
  - Writing to arbitrary paths outside the project or touching/inspecting host credentials (`~/.ssh`, `~/.aws`, auth tokens, host dotfiles) is strictly forbidden.
- **MUTABLE PATHS:** Client modules, parsers, sanitized fixtures (`tests/fixtures/**`), `AGENTS.md`, `.agent/TASK.md`, `.agent/NOTES.md`, `.agent/ENDPOINTS.md`, `.agent/ARCHIVE.md`, `docs/adr/decisions.md`.
- **IMMUTABLE PATHS:** `.env`, raw `.har`/`.pcap` dumps, active session cookies, tokens, PII, host dotfiles (`~/.ssh`, `~/.aws`), live target infrastructure (never flood).
- **FORBIDDEN ACTIONS:**
  - `[P0]` MUST NOT mutate files in other repositories without explicit human permission explaining target repository, affected files, and planned changes.
  - `[P0]` MUST NOT touch or inspect host credentials (`~/.ssh`, `~/.aws`, auth tokens, host dotfiles).
  - `[P0]` MUST NOT flood target or continue after 2 consecutive `401`/`403`/`429` responses; enforce rate-limiting, jittered delays, and backoff.
  - `[P0]` MUST NOT commit passwords, cookies, tokens, or PII, nor push code (`git push` prohibited without explicit human instruction) or run destructive Git commands (`git reset --hard`, `git push --force`).
  - `[P1]` MUST NOT execute live network calls in automated tests; tests MUST run hermetically against mocked static fixtures.
  - `[P1]` MUST NOT invent form fields or parameters; inspect previous HTML/JSON payloads (CSRF tokens, hidden inputs) before POSTing.
  - `[P1]` MUST NOT create task-specific headings (`## [Task XX.Y]`) in `.agent/NOTES.md`. History lives in `git log` and `.agent/ARCHIVE.md`; architectural decisions append to `docs/adr/decisions.md` (never create `.agent/adr/`).
  - `[P2]` MUST NOT invent ad-hoc test runners bypassing the project's canonical test command against sanitized fixtures.

## 2. Priority Ranking & Precedence

| Priority | Tier | Rules & Invariants |
| :---: | :--- | :--- |
| **`[P0]`** | **Target Safety & Anti-Ban** | Mutation containment, zero host credential inspection, rate-limiting, halt on 2 consecutive 401/403/429, credential isolation, `git push` prohibited without authorization. |
| **`[P1]`** | **Endpoint Truth & Hermetic Tests** | `.agent/ENDPOINTS.md` updated BEFORE client code; hermetic tests against static mocked fixtures; single ADR diary (`docs/adr/decisions.md`); `NOTES.md` heading ban. |
| **`[P2]`** | **Client Resilience** | Exponential backoff, jitter, session expiration detection, canonical test runner. |
| **`[P3]`** | **Style & Fixtures** | Technical English for agent directives and commits; Conventional Commits; sanitized fixture hygiene. |

## 3. Modular Context & Hermetic Skills

- **Default Context (Loaded on start):** Read `AGENTS.md`, `.agent/TASK.md`, and `.agent/NOTES.md`.
- **On-Demand Context:**
  - Endpoint catalog: `.agent/ENDPOINTS.md` (load before editing HTTP clients, parsers, or payloads)
  - Reverse engineering playbook: `.agent/skills/reverse-engineering/SKILL.md`
  - Architectural decisions: `docs/adr/decisions.md`
  - Platform/runtime gotchas (when present): `.agent/knowledge/<card>.md`
- **Hermetic Skills & Context Contract:** Procedural guidelines and skills must be self-contained within `.agent/skills/` or injected directly into the prompt by the orchestrator. If an external skill is absent locally, do not wander the host filesystem; ask for it to be injected or provisioned locally.

## 4. Mandatory Execution Protocol

### Step 1: Context Inspection
Read `AGENTS.md`, `.agent/TASK.md`, `.agent/NOTES.md`, and `.agent/ENDPOINTS.md` before editing files.

### Step 2: Select Execution Mode
- **Fast-Path (Ad-Hoc & Operational Requests):** Execute immediately without creating a task in `.agent/TASK.md` for operational checks (verifying a fixture, running smoke tests), microscopic parser fixes with fixture coverage, or read-only inspection.
- **Plan-First Workflow (Tracked Roadmap Tasks):** Required for substantive client implementations, new endpoints, or flow automation. Present an action plan detailing target URLs, cURL replication steps, fixture requirements, and tests, await explicit user approval, then execute the `- [ ]` checklist in `.agent/TASK.md`.

### Step 3: Falsifiable Definition of Done (DoD)
A task MUST NOT be marked complete until all checks pass:
- [ ] Endpoint Documentation: verified request/response contracts documented in `.agent/ENDPOINTS.md`.
- [ ] Sanitized Fixtures: static fixtures in `tests/fixtures/` with zero tokens, cookies, or PII.
- [ ] Automated Tests & Smoke Test: hermetic fixture suite and `./tests/smoke.sh` exit with code 0.
- [ ] Git Cleanliness: `git diff --check` exits with code 0.
- [ ] Knowledge preservation: record obscure external tool/OS/runtime failures in `.agent/knowledge/` ONLY when genuinely encountered with reproducible symptoms (never record target business logic).
- [ ] Atomic Conventional Commit in Technical English and task logged in `.agent/TASK.md`.

## 5. Fail-Stop Protocol (Anti-Ban Circuit Breaker)

If a live probe returns **2 consecutive `401`, `403`, or `429` status codes**, halt immediately to avoid IP/account bans and escalate with:
```yaml
failure_stage: "live_probe | session_handshake | endpoint_fetch"
status_code: 401 | 403 | 429
target_url: "https://example.com/api/target"
consecutive_failures: 2
root_cause_analysis: "session expired | bot detection triggered | rate limit reached"
attempted_fixes:
  - "inspected CSRF token"
  - "checked user-agent headers"
pending_decision: "request new session cookies or adjust delay strategy"
```

## 6. Task Lifecycle & Numbering (`[XX.Y]`)

Format: `[Epic].[Sequence]` with two-digit epics. Maintain **one** active task in `.agent/TASK.md`.
- `00.x`: Discovery & Session | `01.x`: Client & Resilience | `02.x`–`89.x`: Endpoints & Flows | `90.x`: Optimization | `99.x`: Hardening & Release (human approval required).
- **Post-Release Hygiene (`vX.Y.Z`):** Archive completed log to `ARCHIVE.md`, promote validated routes in `.agent/ENDPOINTS.md`, audit `tests/fixtures/`, purge `*.har` dumps, sync `README.md`, and reset numbering.

## 7. Stack & Validation Commands

- **Stack:** HTTP client with timeouts/retries (`[httpx/…]`), DOM/JSON parser, schema validator (`[Pydantic/Zod/…]`), sanitized fixtures in `tests/fixtures/`.
- **Dependencies:** Recommend standard libraries and await explicit user approval before adding dependencies.
- **Baseline smoke test:** `./tests/smoke.sh`
- **Tests & Lint:** `[pytest | npm test | cargo test | go test ./...]` and `[ruff check | npm run lint]`

## 8. Git & Commit Standards

- **Atomic Commits:** Do not mix fixtures and client implementations when independently testable; never stage `.env`, `*.har`, `*.pcap`, or session dumps.
- **Conventional Commits:** `<type>(<scope>): <imperative summary>` in Technical English (`feat`, `fix`, `refactor`, `test`, `chore`, `docs`).
- **No Agent Attribution Trailers:** NEVER append `Co-Authored-By`, `Generated with ...`, or similar AI/agent attribution trailers to commit messages or PR descriptions.
- **Language Invariant:** Author all agent-facing directives, skills, endpoint maps, and logs (`AGENTS.md`, `.agent/*`) in Technical English.
- **Safety:** Local commits allowed when approved; `git push` is prohibited without explicit human authorization.
