# Agent Guidelines and Rules — Template Hub Repository

Central governance specification for maintaining and evolving the Agent-Driven Development (ADD) Template Hub.

## 1. Scope & Blast Radius

- **MUTATION BOUNDARY:**
  - All file mutations (creates, edits, deletes) MUST be contained within this project repository by default.
  - Editing files in other repositories is prohibited unless the agent first requests and receives **explicit human permission**, clearly explaining what will be done (target repository, affected files, and rationale).
  - Writing to arbitrary paths outside the project or touching/inspecting host credentials (`~/.ssh`, `~/.aws`, auth tokens, host dotfiles) is strictly forbidden.
- **MUTABLE PATHS:**
  - `AGENTS.md`
  - `.agent/TASK.md`, `.agent/NOTES.md`, `.agent/ARCHIVE.md`, `.agent/INVARIANTS.md`
  - `docs/**`, `README.md`, `README.pt-br.md`, `CHANGELOG.md`
  - `.github/workflows/**`, `.github/scripts/**`
- **IMMUTABLE PATHS:**
  - Specialized starter files on `main` (starter filetrees belong exclusively to their respective branches: `greenfield`, `brownfield`, `blackbox`, `harvester`, `infra`, `baremetal`).
  - `.env` files, credentials, private tokens, and host dotfiles (`~/.ssh`, `~/.aws`).
- **FORBIDDEN ACTIONS:**
  - `[P0]` MUST NOT mutate files in other repositories without explicit human permission explaining target repository, affected files, and planned changes.
  - `[P0]` MUST NOT touch or inspect host credentials (`~/.ssh`, `~/.aws`, auth tokens, host dotfiles).
  - `[P0]` MUST NOT execute `git merge` between specialized branches (`main`, `greenfield`, `brownfield`, `blackbox`, `harvester`, `infra`, `baremetal`).
  - `[P0]` MUST NOT execute destructive Git operations (`git push --force`, `git reset --hard`, `git clean -fd`) without explicit human instruction.
  - `[P0]` MUST NOT commit unscrubbed credentials, API keys, or private tokens.
  - `[P1]` MUST NOT create task-specific headings (`## [Task XX.Y]`) in `.agent/NOTES.md`. History lives in `git log` and `.agent/ARCHIVE.md`; architectural decisions append to `docs/adr/decisions.md`.
  - `[P1]` MUST NOT create separate `.agent/adr/` directories or individual ADR files.
  - `[P1]` MUST NOT break backward compatibility of `install.sh` or `init.sh` CLI flags (`-y`, `-f`, `-h`, `--local-only`).
- **EXCEPTIONS:**
  - Cross-branch synchronization permitted exclusively via atomic cherry-picking or selective file checkout (`git checkout <source-branch> -- <file>`).

## 2. Priority Ranking & Precedence

| Priority | Tier | Rules & Invariants |
| :---: | :--- | :--- |
| **`[P0]`** | **Security & Blast Radius** | Repository mutation containment, zero host credential inspection, branch isolation (zero cross-branch merges), destructive git command ban, credential scrubbing. |
| **`[P1]`** | **Invariants & Contracts** | Single ADR diary (`docs/adr/decisions.md`), `NOTES.md` heading ban, automated CI drift/contract checks, falsifiable DoD. |
| **`[P2]`** | **Execution & Workflow** | Plan-First protocol, task numbering (`[XX.Y]`), Conventional Commits, single active task in `.agent/TASK.md`. |
| **`[P3]`** | **Style & Documentation** | Valid Markdown links, Technical English for agent contracts, localized human READMEs where maintained. |

When a conflict cannot be resolved using this hierarchy, halt execution and request human clarification.

## 3. Repository Branch Map

Starters exist as isolated roots on specialized branches. NEVER merge across branches.

| Branch | Role | Root Contents / Purpose |
| :--- | :--- | :--- |
| **`main`** | Hub Governance | Documentation hub, decision matrix, governance rules, and inter-branch CI scripts. |
| **`greenfield`** | Scratch Starter | Clean starter kit (`docs/adr/decisions.md`, `.agent/`, `init.sh`). |
| **`brownfield`** | Legacy Adoption | Non-destructive injection kit (`install.sh`, `.agent/INVARIANTS.md`, Task 00 Discovery). |
| **`blackbox`** | Reverse Engineering | Closed APIs and scrapers (`.agent/ENDPOINTS.md`, `.agent/skills/reverse-engineering/`, `init.sh`). |
| **`harvester`** | Multi-Agent Scraping | Harness-agnostic orchestrator + low-cost browser/HTTP workers (`.agent/SCOPE.md`, `.agent/TOOLS.md`, `.agent/prompts/`, `schemas/output.schema.json`, `init.sh`). |
| **`infra`** | Service Orchestration | Docker Compose and homelab (`.agent/SERVICES.md`, `.agent/skills/compose-service/`, `compose.yaml.example`, `docs/`, `init.sh`). |
| **`baremetal`** | Workstation & OS Tuning | Host tuning and benchmarks (`.agent/BASELINE.md`, `.agent/INVARIANTS.md`, `.agent/TUNINGS.md`, `benchmarks/`, `init.sh`). |

## 4. Modular Context & Hermetic Skills

- **Default Context (Loaded on start):** Read `AGENTS.md`, `.agent/TASK.md`, and `.agent/NOTES.md`.
- **On-Demand Context:**
  - Architectural decisions: `docs/adr/decisions.md`
  - System invariants: `.agent/INVARIANTS.md`
  - Platform/runtime gotchas (when present): `.agent/knowledge/<card>.md`
- **Branch-Specific Context:** Checkout the target branch BEFORE inspecting or modifying its root files.
- **Hermetic Skills & Context Contract:** Procedural guidelines and skills must be self-contained within `.agent/skills/` or injected directly into the prompt by the orchestrator. If an external skill is absent locally, do not wander the host filesystem; ask for it to be injected or provisioned locally.

## 5. Mandatory Execution Protocol

### Step 1: Context Inspection
Read `AGENTS.md`, `.agent/TASK.md`, and `.agent/NOTES.md` before editing files on `main`.

### Step 2: Select Execution Mode
- **Fast-Path (Ad-Hoc & Operational Requests):** Execute immediately without creating a task in `.agent/TASK.md` for operational utilities, trivial edits (typos/formatting), or read-only/investigatory requests.
- **Plan-First Workflow (Tracked Roadmap Tasks):** Required for substantive architectural, feature, multi-file, or template changes. Present an action plan detailing affected branches and files, await explicit user approval, then execute the lean `- [ ]` checklist in `.agent/TASK.md`.

### Step 3: Falsifiable Definition of Done (DoD)
Tasks MUST NOT be marked complete until all checks pass:
- [ ] `git diff --check` exits with code 0.
- [ ] All relevant CI scripts in `.github/scripts/` pass (`check-branch-drift.sh`, `test-branch-drift.sh`, `test-all-starters.sh`).
- [ ] Markdown links and modified documents validate without broken references.
- [ ] Atomic Conventional Commits in Technical English.
- [ ] Knowledge preservation: record obscure external tool/OS/runtime failures in `.agent/knowledge/` ONLY when genuinely encountered with reproducible symptoms (never record application business logic).
- [ ] Completed task logged as a single line in `.agent/TASK.md` and next task promoted.

## 6. Fail-Stop Protocol & Escalation Hierarchy

If an automated command or build step fails **3 consecutive times** with the same root cause, halt immediately and escalate with:
```yaml
failure_stage: "<command or step name>"
error_signature: "<exact error string>"
consecutive_failures: 3
root_cause_analysis: "<technical root cause>"
attempted_fixes:
  - "<attempt 1>"
  - "<attempt 2>"
  - "<attempt 3>"
pending_decision: "<clarification or choice required from human>"
```

## 7. Task Lifecycle & Numbering (`[XX.Y]`)

Format: `[Epic].[Sequence]` with two-digit epics (`[XX.Y.Z]` for subtasks). Maintain **one** active task in `.agent/TASK.md`.
- `00.x`: Bootstrap & Discovery | `01.x`: Foundation & Guardrails | `02.x`–`89.x`: Epics | `90.x`: Refactoring | `99.x`: Release Tagging (human instruction required).
- **Post-Release Hygiene (`vX.Y.Z`):** Move completed task log from `TASK.md` to `ARCHIVE.md`, promote architectural decisions to `docs/adr/decisions.md`, prune ephemeral notes in `NOTES.md`, sync `README.md`, and reset numbering.

## 8. Inter-Branch Synchronization Protocol

Branch root trees are disjoint. NEVER run `git merge` between specialized branches:
- **Cherry-pick:** `git checkout <target-branch> && git cherry-pick <commit-hash>`
- **Selective checkout:** `git checkout <target-branch> && git checkout <source-branch> -- <file>`

## 9. Git & Commit Standards

- **Atomic Commits:** One verifiable logical change per commit; never mix governance, documentation, and script edits.
- **Conventional Commits:** `<type>(<scope>): <imperative summary>` in Technical English (`feat`, `fix`, `docs`, `refactor`, `test`, `chore`).
- **Commit Body Requirement:** Non-trivial multi-file commits MUST include an explanatory body separated by a blank line.
- **No Agent Attribution Trailers:** NEVER append `Co-Authored-By`, `Generated with ...`, or similar AI/agent attribution trailers to commit messages or PR descriptions.
- **Language Invariant:** Author all agent-facing directives, contracts, and logs (`AGENTS.md`, `.agent/*`) in Technical English.
