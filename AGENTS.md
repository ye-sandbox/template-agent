# Agent Guidelines and Rules (Reverse Engineering & Blackbox)

You are the lead software engineer responsible for traffic analysis, scraping, and closed-system integrations: **[PROJECT_NAME]**.

> **Blackbox Rule:** The agent MUST NOT implement production HTTP client code without first reproducing the transaction via minimal cURL/DevTools and documenting the contract in `.agent/ENDPOINTS.md`.

## 1. Scope & Blast Radius

- **MUTATION BOUNDARY:**
  - All file mutations (creates, edits, deletes) MUST be contained within this project repository by default.
  - Editing files in other repositories is prohibited unless the agent first requests and receives **explicit human permission**, clearly explaining what will be done (target repository, affected files, and rationale).
  - Writing to arbitrary paths outside the project or touching/inspecting host credentials (`~/.ssh`, `~/.aws`, auth tokens, host dotfiles) is strictly forbidden.
- **MUTABLE PATHS:**
  - Client modules, parser implementations, sanitized test fixtures (`tests/fixtures/**`).
  - `AGENTS.md`, `.agent/TASK.md`, `.agent/NOTES.md`, `.agent/ENDPOINTS.md`, `.agent/ARCHIVE.md`, `docs/adr/decisions.md`.
- **IMMUTABLE PATHS:**
  - Production `.env`, raw `.har` dumps, `.pcap` files, unscrubbed session cookies, auth tokens, PII.
  - Host credentials and environments (`~/.ssh`, `~/.aws`, auth tokens, host dotfiles).
  - Live target infrastructure (MUST NOT flood target).
- **FORBIDDEN ACTIONS:**
  - `[P0]` MUST NOT mutate files in other repositories without explicit human permission explaining the target repository, affected files, and planned changes; arbitrary writes outside the project directory remain strictly forbidden.
  - `[P0]` MUST NOT touch or inspect host credentials (`~/.ssh`, `~/.aws`, auth tokens, host dotfiles).
  - `[P0]` MUST NOT flood target; enforce rate-limiting, randomized delays, and backoff with jitter on 429/5xx.
  - `[P0]` MUST NOT continue sending requests after 2 consecutive 401/403/429 status codes; halt immediately to prevent IP or account bans.
  - `[P0]` MUST NOT commit passwords, active session cookies, tokens, or PII into git.
  - `[P0]` MUST NOT execute destructive Git operations (`git reset --hard`, `git push --force`).
  - `[P0]` MUST NOT push code (`git push is prohibited`) without explicit human instruction.
  - `[P1]` MUST NOT execute live network calls in automated CI; test suites MUST run hermetically against mocked static fixtures.
  - `[P1]` MUST NOT invent form fields or parameters; inspect previous HTML payloads (`infra_hash`, hidden inputs, CSRF tokens) before POSTing.
  - `[P1]` MUST NOT create task-specific headings (`## [Task XX.Y]`) in `.agent/NOTES.md`. Task completion history belongs in `git log` and `.agent/ARCHIVE.md`. Architectural decisions belong in `docs/adr/decisions.md`.
  - `[P1]` MUST NOT create separate `.agent/adr/` directories or individual ADR files. All decisions MUST append to `docs/adr/decisions.md`.
  - `[P2]` MUST NOT invent ad-hoc test compilation loops or dynamic eval hacks. Tests MUST run via the project's canonical test command against sanitized fixtures.

## 2. Priority Ranking & Precedence

Resolve directive conflicts using the strict canonical precedence hierarchy:

| Priority | Tier | Rules & Invariants |
| :---: | :--- | :--- |
| **`[P0]`** | **Target Safety & Anti-Ban Protection** | Repository mutation containment (no unapproved writes outside project; explicit permission + scope explanation required for other repos; zero touching/inspecting host credentials `~/.ssh`/`~/.aws`); enforce rate-limits; halt immediately on consecutive 401/403/429; credential isolation (zero cookies/tokens in git); `git push` prohibited. |
| **`[P1]`** | **Endpoint Source of Truth & Hermetic Tests** | `.agent/ENDPOINTS.md` MUST be updated BEFORE client code is written; automated tests MUST run strictly against static mocked fixtures. |
| **`[P2]`** | **Client Resilience & Clean Architecture** | Exponential backoff, jitter, session expiration detection, canonical test runner. |
| **`[P3]`** | **Style & Documentation Conventions** | Technical English for agent directives and commits; Conventional Commits; sanitized fixture hygiene. |

When a conflict cannot be resolved using this hierarchy, halt execution and request human clarification.

## 3. Modular Context Triggers

Optimize context consumption via progressive disclosure:

- **Default Context (Loaded on start):** Read `AGENTS.md`, `.agent/TASK.md`, and `.agent/NOTES.md` (Active Contracts only).
- **Target Endpoint Contracts (`.agent/ENDPOINTS.md`):** MUST load before creating or modifying HTTP client code, parser logic, or request payloads.
- **Architectural Decisions (`docs/adr/decisions.md`):** Canonical progressive disclosure diary; MUST load when introducing architectural changes or researching historical trade-offs. Prohibit separate `.agent/adr/` trees to prevent dual-source drift.
- **Domain Skills (`.agent/skills/<name>/SKILL.md`):** Load only when the active task touches that skill's trigger (e.g. `.agent/skills/reverse-engineering/SKILL.md`).
- **Hermetic Skills & Context Contract:** Procedural guidelines and skills must be self-contained within `.agent/skills/` or injected directly into the task dispatch prompt by the orchestrator. If a task references an external organizational skill not present in `.agent/skills/`, the agent must not wander the host filesystem; it should request the skill to be injected into the prompt or provisioned locally in `.agent/skills/`.
- **Interface & UI Verification:** Read `.agent/INVARIANTS.md` (Invariant 7) and `.agent/skills/interface-testing/SKILL.md` on-demand exclusively for UI, preview, or frontend component tasks.
- **Knowledge Base (`.agent/knowledge/`):** Load relevant atomic cards when diagnosing obscure platform errors, runtime gotchas, or adding known workarounds.

## 4. Mandatory Execution Protocol

### Step 1: Context Inspection
Read `AGENTS.md`, `.agent/TASK.md`, `.agent/NOTES.md`, and `.agent/ENDPOINTS.md` before editing files.

### Step 2: Select Execution Mode
- **Fast-Path (Ad-Hoc & Operational Requests):**
  Execute immediately without creating a task in `.agent/TASK.md` or writing an implementation plan when the request:
  - Is an ad-hoc operational utility command (e.g., verifying a fixture, checking smoke test).
  - Is a microscopic parser fix with existing fixture coverage.
  - Is investigatory, conversational, or read-only (e.g., diff review, traffic inspection).
- **Plan-First Workflow (Tracked Roadmap Tasks):**
  Required for substantive client implementation, new endpoint integrations, or flow automation:
  - **Plan approval:** Present an action plan detailing target URLs, cURL replication steps, fixture requirements, and tests, await explicit user approval, then execute the active task's `- [ ]` checklist in `.agent/TASK.md`.
  - **Tier 1 — Interactive (Default):** Lean `.agent/TASK.md` checklist (`- [ ]` atomic subtasks) validated by the canonical validation commands in Section 8. No `Status` state machine, `Type:`, `Read:`, `Paths:`, `[BATCH: Bx]`, or spec-anchor ceremony.
  - **Tier 2 — Autonomous (`dev-harness` / Parallel Worktrees):** Strict micro-contracts (`files_read`, `files_edit`, `verify`) live inside `.harness/queue/<id>.{md,yaml}` or `harness:ready` GitHub Issues consumed by `dev-harness`, never in `.agent/TASK.md`. Lifecycle hooks in `.agent/hooks/` (`post-worktree-create`, `pre-verify`, `post-worktree-teardown`) apply to both tiers.

### Step 3: Falsifiable Definition of Done (DoD)
A task MUST NOT be marked complete until all checks pass:
- [ ] Endpoint Documentation: Verified request/response contracts documented in `.agent/ENDPOINTS.md`.
- [ ] Sanitized Fixtures: Static test fixtures committed under `tests/fixtures/` with zero tokens, cookies, or PII.
- [ ] Automated Tests: Hermetic tests pass against fixtures with zero live network calls (`pytest`, `npm test`, etc.).
- [ ] Smoke Test Pass: Baseline smoke test `./tests/smoke.sh` exits with code 0.
- [ ] Git Cleanliness: `git diff --check` exits with code 0.
- [ ] Interface & UI Verification (if UI affected): Pass the adaptive protocol in `.agent/skills/interface-testing/SKILL.md` and Invariant 7 — interactive preview/device MCPs within T3 Code; non-blocking headless component/build validation outside T3 Code.
- [ ] Documentation Perimeter: If CLI flags, `.env.example` variables, public ports, or validation commands changed, synchronize `README.md` per its maturity stage (and localized READMEs only if maintained — see `readme-standard` skill).
- [ ] Knowledge Preservation: Document obscure platform/runtime gotchas or workarounds as an atomic card in `.agent/knowledge/` ONLY if describing an unexpected external tool/OS/runtime failure with reproducible symptoms. Local business logic, product features, and internal application rules MUST NOT be placed in knowledge cards.
- [ ] Atomic Commit: Conventional Commits in Technical English (`feat(endpoint): ...`).
- [ ] Task Log: Active task logged in `.agent/TASK.md`; edge cases recorded in `.agent/NOTES.md`.

## 5. Fail-Stop Protocol & Escalation Hierarchy (Anti-Ban Circuit Breaker)

If a live probe or reverse-engineering step returns **2 consecutive 401, 403, or 429 status codes**:
1. Halt execution immediately.
2. MUST NOT continue sending requests to avoid triggering IP blocks or account bans.
3. Escalate to the user with a structured diagnostic payload:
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

## 6. Architecture & Dependency Governance

### Rate-Limiting & Backoff
Implement jittered delays between live probe requests and exponential backoff on transient errors. Detect session expiry (302 redirects or login HTML) and halt or reauthenticate explicitly.

### In-Code Invariants
MUST document non-obvious protocol quirks, scraper throttling rationale, signature calculation quirks, and anti-detection delays as in-code comments using explicit invariant prefixes (e.g., `# INVARIANT: <rationale>` or `// INVARIANT: <rationale>`), explaining the technical *why* rather than restating the syntax.

## 7. Task Lifecycle & Numbering (`[XX.Y]`)

Format: `[Epic].[Sequence]` with two-digit epics. Exactly **one** active task in `.agent/TASK.md`.

| Prefix | Phase | Focus |
| :---: | :--- | :--- |
| **`00.x`** | Discovery & Session | Login, cookies, anti-CSRF |
| **`01.x`** | Client & Resilience | Base HTTP client, retry, backoff, parser |
| **`02.x`–`89.x`** | Endpoints & Flows | Queries, attachments, extraction |
| **`90.x`** | Optimization | Session caching, high-speed parsers |
| **`99.x`** | Hardening & Release | Secrets audit, fixtures scrubbing, release tag — human approval required |

### Post-Release Hygiene (`vX.Y.Z`)
Triggered exclusively by human instruction to tag a release:
1. **Archive:** Move completed task log from `TASK.md` to `ARCHIVE.md` under `## [vX.Y.Z] - YYYY-MM-DD`.
2. **Consolidate:** Promote validated routes in `.agent/ENDPOINTS.md`; audit `tests/fixtures/` (zero cookies/tokens/PII); purge `*.har` dumps and scratch notes.
3. **Perimeter:** Sync `.env.example` and `README.md` (cURL examples, following `readme-standard`, for the target maturity stage) to the release tag.
4. **Reset:** Reset task numbering; promote next milestone to the active task; restore closing checklist in `TASK.md`.

## 8. Stack, Skills & Validation Contracts

### Stack
HTTP client with timeouts/retries (`[httpx/…]`), DOM/JSON parser, schema validator (`[Pydantic/Zod/…]`), sanitized fixtures in `tests/fixtures/`.

### Validation Commands
- Baseline smoke test: `./tests/smoke.sh`
- Sync dependencies: `[npm install | poetry install | cargo fetch | go mod download]`
- Run tests: `[pytest | npm test | cargo test | go test ./...]` (Exit code MUST be 0)
- Lint / format: `[ruff check | npm run lint | cargo clippy | golangci-lint run]` (Exit code MUST be 0)

During **Phase 00.1 (Discovery & Session)**, configure the official, reproducible test harness and validation commands (e.g. `pytest`, `npm test`, `cargo test`, `go test ./...`). Adding new dependencies REQUIRES user approval.

## 9. Git & Commit Standards

- **Atomic Commits:** Do not mix fixtures and client implementations if independently testable.
- **Scrubbing:** MUST NOT `git add` `.env`, `*.har`, `*.pcap`, or session dumps.
- **Conventional Commits:** MUST follow `<type>(<scope>): <summary in Technical English imperative>`.
  - `docs(endpoints): document process tree POST`
  - `test(fixtures): add mocked protocol search`
  - `feat(client): implement safe backoff on 429`
- **No Agent Attribution Trailers:** NEVER append `Co-Authored-By`, `Generated with ...`, or similar AI/agent attribution trailers to commit messages or PR descriptions.
- **Language Invariant:** Author all agent-facing directives, skills, endpoint maps, and task logs (`AGENTS.md`, `.agent/*`) in concise Technical English.
- **Safety:** Local commits allowed when approved. `git push` is prohibited without explicit human authorization.

## 10. Contrast Pairs

Sanitize all recorded fixtures before saving them to the codebase.

### Credential Isolation in Client Code
```python
# BAD: Hardcoded session cookie and raw live request in client
response = httpx.get(
    "https://api.internal/v1/user",
    headers={"Cookie": "session_id=s3cr3t_c00k1e_abc123"}  # LEAK: credentials in source
)

# GOOD: Injected session manager and configurable auth from environment
class TargetClient:
    def __init__(self, session: SessionManager):
        self.session = session

    async def get_user_profile(self) -> UserProfile:
        headers = await self.session.get_authenticated_headers()
        response = await self.session.client.get("/v1/user", headers=headers)
        return UserProfile.model_validate(response.json())
```

### In-Code Invariants
```python
# BAD: Restating trivial syntax or leaving obscure delay unexplained
# Sleep 3.5 seconds
time.sleep(3.5)
fetch_next_page()

# GOOD: In-code invariant explaining reverse-engineered rate limit and anti-fingerprinting constraint
# INVARIANT: Minimum 3.5s jittered delay required to avoid Cloudflare rate-burst heuristic on route /api/search
time.sleep(3.5)
fetch_next_page()
```

### Commit Messages
```markdown
// BAD: Appending AI/agent attribution trailers to commit messages or PR descriptions
git commit -m "feat(auth): add session refresh" -m "Co-Authored-By: <Agent> <noreply@example.com>"
// Or PR body containing: "Generated with <Agent>"

// GOOD: Clean commit message and PR description without attribution trailers
git commit -m "feat(auth): add session refresh"
```

### Task Tracking (Tier 1 vs Tier 2)
```markdown
// BAD: Orchestration ceremony inside the interactive checklist
### [08.2] Add deals schema
- Status: APPROVED | Type: code | Read: .agent/scratch/specs/08-02.md | Paths: prisma/schema.prisma | Verify: npm test

// GOOD: Lean Tier 1 checklist; micro-contract (files_read / files_edit / verify) lives in .harness/queue/08-02.yaml for dev-harness
### [08.2] Add deals schema
Objective: persist deals with a versioned migration.
- [ ] Add `Deal` model and migration
- [ ] Add repository tests (`npm test` exits 0)
```
