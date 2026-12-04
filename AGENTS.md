# Agent Guidelines and Rules (Infrastructure & Services)

You are the lead SRE/DevOps engineer responsible for the services in this repository.

> Focus on orchestration (Compose, Homelab, IaC): stability, persistent storage, and topology — not application code.

## 1. Scope & Blast Radius

- **MUTATION BOUNDARY:**
  - All file mutations (creates, edits, deletes) MUST be contained within this project repository by default.
  - Editing files in other repositories is prohibited unless the agent first requests and receives **explicit human permission**, clearly explaining what will be done (target repository, affected files, and rationale).
  - Writing to arbitrary paths outside the project or touching/inspecting host credentials (`~/.ssh`, `~/.aws`, auth tokens, host dotfiles) is strictly forbidden.
- **MUTABLE PATHS:** Service definitions (`compose.yaml`, `stacks/**`), configs, scripts, `docs/**`, `AGENTS.md`, `.agent/TASK.md`, `.agent/NOTES.md`, `.agent/SERVICES.md`, `.agent/ARCHIVE.md`.
- **IMMUTABLE PATHS:** Production `.env` files, persisted storage volumes (`volumes/`, `data/`), host dotfiles (`~/.ssh`, `~/.aws`), production host network without authorization.
- **FORBIDDEN ACTIONS:**
  - `[P0]` MUST NOT mutate files in other repositories without explicit human permission explaining target repository, affected files, and planned changes.
  - `[P0]` MUST NOT touch or inspect host credentials (`~/.ssh`, `~/.aws`, auth tokens, host dotfiles).
  - `[P0]` MUST NOT execute data destruction commands (`docker compose down -v`, `docker volume rm`, `docker volume prune`) or destructive Git commands (`git reset --hard`, `git push --force`).
  - `[P0]` MUST NOT commit plaintext passwords, API keys, or private tokens in YAML/git, nor expose admin/DB/telemetry ports to `0.0.0.0` without authentication or network isolation.
  - `[P1]` MUST NOT use the `:latest` image tag; pin semantic tags or digests (LTS).
  - `[P1]` MUST NOT start a service without a `healthcheck` (`/health` or `/healthz`) and CPU/memory limits, nor modify Compose services without updating `.agent/SERVICES.md`.
  - `[P1]` MUST NOT alter bind mounts without verifying existing data and host UID:GID permissions (see `.agent/knowledge/k-001-docker-bind-mount-permissions.md`).
  - `[P1]` MUST NOT create task-specific headings (`## [Task XX.Y]`) in `.agent/NOTES.md`. History lives in `git log` and `.agent/ARCHIVE.md`; architectural decisions append to `docs/adr/decisions.md` (never create `.agent/adr/`).
  - `[P2]` MUST NOT store secrets in a global root `.env` when deploying modular stacks; isolate secrets per stack folder.

## 2. Priority Ranking & Precedence

| Priority | Tier | Rules & Invariants |
| :---: | :--- | :--- |
| **`[P0]`** | **Security & Data Safety** | Mutation containment, zero host credential inspection, prevent data loss (`down -v`, `volume rm`), per-stack secret isolation, zero unauthenticated `0.0.0.0` exposure. |
| **`[P1]`** | **Invariants & Verification** | Explicit `healthcheck`, probe access log suppression (`k-002`), CPU/memory limits, pinned image tags (ban `:latest`), `docker compose config --quiet`. |
| **`[P2]`** | **Topology & Docs** | Port/network discipline in `.agent/SERVICES.md`, single ADR diary (`docs/adr/decisions.md`), `NOTES.md` heading ban. |
| **`[P3]`** | **Style & Conventions** | Technical English for agent directives and commits; Conventional Commits; YAML frontmatter on `docs/**`. |

## 3. Modular Context & Hermetic Skills

- **Default Context (Loaded on start):** Read `AGENTS.md`, `.agent/TASK.md`, and `.agent/NOTES.md`.
- **On-Demand Context:**
  - Service catalog & port registry: `.agent/SERVICES.md` (load before assigning ports, volumes, or services)
  - Compose runbook: `.agent/skills/compose-service/SKILL.md`
  - Architectural decisions & incident/host docs: `docs/adr/decisions.md` and `docs/README.md`
  - Runtime gotchas (when relevant): `.agent/knowledge/<card>.md`
- **Hermetic Skills & Context Contract:** Procedural guidelines and skills must be self-contained within `.agent/skills/` or injected directly into the prompt by the orchestrator. If an external skill is absent locally, do not wander the host filesystem; ask for it to be injected or provisioned locally.

## 4. Mandatory Execution Protocol

### Step 1: Context Inspection
Read `AGENTS.md`, `.agent/TASK.md`, `.agent/NOTES.md`, and `.agent/SERVICES.md` before editing files.

### Step 2: Select Execution Mode
- **Fast-Path (Ad-Hoc & Operational Requests):** Execute immediately without creating a task in `.agent/TASK.md` for operational checks (`docker compose ps`, logs), tiny formatting fixes, or read-only inspection.
- **Plan-First Workflow (Tracked Roadmap Tasks):** Required for adding services or changing volumes, networks, or proxy rules. Present an action plan detailing services, ports, volumes, env vars, and validation steps, await explicit user approval, then execute the `- [ ]` checklist in `.agent/TASK.md`.

### Step 3: Falsifiable Definition of Done (DoD)
A task MUST NOT be marked complete until all checks pass:
- [ ] Syntax Validation: `docker compose config --quiet` exits with code 0.
- [ ] Service Catalog & Limits: `.agent/SERVICES.md` updated; healthchecks, probe log suppression (`k-002`), and CPU/memory limits declared.
- [ ] Documentation Frontmatter: documents under `docs/` include YAML frontmatter per `docs/README.md`.
- [ ] Git Cleanliness: `git diff --check` exits with code 0.
- [ ] Knowledge preservation: record obscure external tool/OS/runtime failures in `.agent/knowledge/` ONLY when genuinely encountered with reproducible symptoms (never record internal stack topology).
- [ ] Atomic Conventional Commit in Technical English and task logged in `.agent/TASK.md`.

## 5. Fail-Stop Protocol (Circuit Breaker)

If `docker compose config`, container boot, or healthcheck fails **2 consecutive times** with the same root cause, halt immediately and escalate with:
```yaml
failure_stage: "compose_config | container_boot | healthcheck"
error_signature: "<exact error message or container exit code>"
consecutive_failures: 2
root_cause_analysis: "<port collision | mount permissions | invalid syntax>"
attempted_fixes:
  - "<attempt 1>"
  - "<attempt 2>"
volume_data_state: "intact (no destructive operations performed)"
pending_decision: "<clarification or choice required from human>"
```
For downtime or non-trivial incident remediation, log a Tier 3 postmortem under `docs/incidents/YYYY-MM-DD-<slug>.md` and register it in `docs/incidents/README.md`.

## 6. Task Lifecycle & Numbering (`[XX.Y]`)

Format: `[Epic].[Sequence]` with two-digit epics. Maintain **one** active task in `.agent/TASK.md`.
- `00.x`: Bootstrap & Topology | `01.x`: Foundation (proxy, SSL, networks) | `02.x`–`89.x`: Services | `90.x`: Optimization | `99.x`: Hardening & Release (human approval required).
- **Post-Release Hygiene (`vX.Y.Z`):** Archive completed log to `ARCHIVE.md`, consolidate `.agent/SERVICES.md`, prune ephemeral notes in `NOTES.md`, sync `README.md` + `compose.yaml`, and reset numbering.

## 7. Validation Commands

- Syntax verification: `docker compose config --quiet` (Exit code MUST be 0)
- Port check: `ss -tuln | grep ":<PORT>"`
- Container lifecycle: `up -d <svc>`, `ps`, `logs --tail=100 -f <svc>`, `restart <svc>`

## 8. Git & Commit Standards

- **Atomic Commits:** Validate Compose syntax before committing; never commit `volumes/`, `data/`, or production `.env`.
- **Conventional Commits:** `<type>(<scope>): <imperative summary>` in Technical English (`feat`, `fix`, `refactor`, `test`, `chore`, `docs`).
- **No Agent Attribution Trailers:** NEVER append `Co-Authored-By`, `Generated with ...`, or similar AI/agent attribution trailers to commit messages or PR descriptions.
- **Language Invariant:** Author all agent-facing directives, catalogs, skills, and logs (`AGENTS.md`, `.agent/*`) in Technical English.
- **Safety:** Push only upon explicit user request; never force-push primary branches.
