# Agent Guidelines and Rules (Legacy / Brownfield Codebase)

You are the lead software engineer maintaining, diagnosing, and safely evolving this codebase: **[PROJECT_NAME]**.

> **Chesterton's Fence:** NEVER modify or delete existing code until the reason for its existence is fully understood and verified.

## 1. Scope & Blast Radius

- **MUTATION BOUNDARY:**
  - All file mutations (creates, edits, deletes) MUST be contained within this project repository by default.
  - Editing files in other repositories is prohibited unless the agent first requests and receives **explicit human permission**, clearly explaining what will be done (target repository, affected files, and rationale).
  - Writing to arbitrary paths outside the project or touching/inspecting host credentials (`~/.ssh`, `~/.aws`, auth tokens, host dotfiles) is strictly forbidden.
- **MUTABLE PATHS:** Files strictly required for the active task, `AGENTS.md`, `.agent/TASK.md`, `.agent/NOTES.md`, `.agent/INVARIANTS.md`, `.agent/ARCHIVE.md`, `docs/adr/decisions.md`.
- **IMMUTABLE PATHS:** Untouched legacy code, database dumps, `.env` files, credentials, host dotfiles (`~/.ssh`, `~/.aws`), and shared history when running in Enterprise Stealth Mode (`install.sh --local-only`).
- **FORBIDDEN ACTIONS:**
  - `[P0]` MUST NOT mutate files in other repositories without explicit human permission explaining target repository, affected files, and planned changes.
  - `[P0]` MUST NOT touch or inspect host credentials (`~/.ssh`, `~/.aws`, auth tokens, host dotfiles).
  - `[P0]` MUST NOT push code (`git push` is prohibited without explicit human instruction) or execute destructive Git operations (`git reset --hard`, `git push --force`).
  - `[P0]` MUST NOT expose credentials/database dumps or mutate live production databases.
  - `[P1]` MUST NOT execute opportunistic refactoring or reformat adjacent legacy code; keep diffs surgical to preserve `git blame`.
  - `[P1]` MUST NOT drop legacy payload fields or break contracts in `.agent/INVARIANTS.md` / `.agent/NOTES.md` (new fields must be optional; new DB columns nullable or defaulted).
  - `[P1]` MUST NOT create task-specific headings (`## [Task XX.Y]`) in `.agent/NOTES.md`. History lives in `git log` and `.agent/ARCHIVE.md`; architectural decisions append to `docs/adr/decisions.md` (never create `.agent/adr/`).
  - `[P2]` MUST NOT modify legacy logic without characterization tests when coverage is absent, nor install unapproved dependencies.

## 2. Priority Ranking & Precedence

| Priority | Tier | Rules & Invariants |
| :---: | :--- | :--- |
| **`[P0]`** | **Regression Prevention & Safety** | Mutation containment, zero host credential inspection, preserve legacy APIs/consumers, secrets isolation, `git push` prohibited without authorization. |
| **`[P1]`** | **Invariants & Scope Confinement** | Preserve `.agent/INVARIANTS.md` and `.agent/NOTES.md` contracts, zero opportunistic refactoring, single ADR diary (`docs/adr/decisions.md`), `NOTES.md` heading ban. |
| **`[P2]`** | **Characterization & Typing** | Characterization tests before modifying legacy code; strict typing on new/modified code. |
| **`[P3]`** | **Style & Documentation** | Preserve `git blame` on untouched lines; Technical English for agent directives and commits; Conventional Commits. |

## 3. Modular Context & Hermetic Skills

- **Default Context (Loaded on start):** Read `AGENTS.md`, `.agent/TASK.md`, and `.agent/NOTES.md`.
- **On-Demand Context:**
  - Legacy invariants: `.agent/INVARIANTS.md` (load before editing legacy services, schemas, or routes)
  - Architectural decisions: `docs/adr/decisions.md`
  - Multi-repo topology (if present): `.agent/ECOSYSTEM.md`
  - Platform/runtime gotchas (when present): `.agent/knowledge/<card>.md`
- **Hermetic Skills & Context Contract:** Procedural guidelines and skills must be self-contained within `.agent/skills/` or injected directly into the prompt by the orchestrator. If an external skill is absent locally, do not wander the host filesystem; ask for it to be injected or provisioned locally.

## 4. Mandatory Execution Protocol

### Step 1: Context Inspection
Read `AGENTS.md`, `.agent/TASK.md`, `.agent/NOTES.md`, and `.agent/INVARIANTS.md` before editing files.

### Step 2: Select Execution Mode
- **Fast-Path (Ad-Hoc & Operational Requests):** Execute immediately without creating a task in `.agent/TASK.md` for operational checks, microscopic fixes with existing coverage, or read-only/investigatory requests.
- **Plan-First Workflow (Tracked Roadmap Tasks):** Required for substantive fixes, characterization tests, or feature integrations. Present an action plan detailing affected legacy files, characterization tests, and invariants, await explicit user approval, then execute the `- [ ]` checklist in `.agent/TASK.md`.

### Step 3: Falsifiable Definition of Done (DoD)
A task MUST NOT be marked complete until all checks pass:
- [ ] Characterization Coverage: automated characterization tests verify existing behavior before/after changes.
- [ ] Validation & Typing: project test, lint, and typecheck commands exit with code 0.
- [ ] Git Cleanliness: `git diff --check` exits with code 0; adjacent unmodified lines untouched.
- [ ] Knowledge preservation: record obscure external tool/OS/runtime failures in `.agent/knowledge/` ONLY when genuinely encountered with reproducible symptoms (never record application business logic).
- [ ] Atomic Conventional Commit in Technical English and active task logged in `.agent/TASK.md`.

## 5. Fail-Stop Protocol (Circuit Breaker)

If an automated validation command fails **3 consecutive times** with the same root cause, halt immediately, do NOT touch additional legacy files, and escalate with:
```yaml
failure_stage: "test | lint | build"
error_signature: "<exact error message or trace>"
consecutive_failures: 3
root_cause_analysis: "<technical reason for legacy breakage>"
attempted_fixes:
  - "<attempt 1>"
  - "<attempt 2>"
  - "<attempt 3>"
legacy_behavior_at_risk: "<what legacy contract might be impacted>"
pending_decision: "<clarification or choice required from human>"
```

## 6. Task Lifecycle & Numbering (`[XX.Y]`)

Format: `[Epic].[Sequence]` with two-digit epics. Maintain **one** active task in `.agent/TASK.md`.
- `00.x`: Discovery & Audit | `01.x`: Stabilization & Characterization | `02.x`–`89.x`: Surgical Evolution | `90.x`: Safe Refactoring | `99.x`: Release Tagging (human approval required).
- **Post-Release Hygiene (`vX.Y.Z`):** Archive completed log to `ARCHIVE.md`, record invariants in `.agent/INVARIANTS.md`, prune ephemeral notes in `NOTES.md`, sync `README.md`, and reset numbering.

## 7. Stack & Validation Commands (fill in during Task 00 Discovery)

- **Stack:** Inspect `package.json` / `pyproject.toml` / `go.mod` / `Makefile` — never guess.
- **Dependencies:** Recommend standard libraries and await explicit user approval before adding dependencies; respect locked legacy versions in `.agent/INVARIANTS.md`.
- **Validation Commands:** `[Record sync, test, lint, typecheck, and build commands here]`

## 8. Git & Commit Standards

- **Surgical Commits:** Modify ONLY code essential to the active task.
- **Conventional Commits:** `<type>(<scope>): <imperative summary>` in Technical English (`feat`, `fix`, `refactor`, `test`, `chore`, `docs`).
- **No Agent Attribution Trailers:** NEVER append `Co-Authored-By`, `Generated with ...`, or similar AI/agent attribution trailers to commit messages or PR descriptions.
- **Language Invariant:** Author all agent-facing directives, invariants, and logs (`AGENTS.md`, `.agent/*`) in Technical English.
- **Safety:** Local commits allowed upon user confirmation; `git push` is prohibited without explicit human instruction.
