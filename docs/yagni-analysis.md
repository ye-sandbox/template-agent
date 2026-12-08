# YAGNI Analysis & Pruning Blueprint

> Formal audit of speculative complexity, cross-branch CI coupling, and baseline token overhead across `main` and the five starter branches (`greenfield`, `brownfield`, `blackbox`, `infra`, `baremetal`), initiated on 2026-12-03.

---

## 1. Executive Summary

Following ADR `[11.2]` (`2026-11-17`, moving the heavy `[BATCH: Bx]` / `[PARALLEL: Wx]` swarm workflow to `ye-sandbox/template-agent-swarm`), the repository still injects significant Tier 2 orchestration, personal homelab LLM gateway topology, UI testing skills, and multi-repo scaffolding into **every** initialized project — enforced across all 6 branches by `check-branch-drift.sh` and `assert-starter-contracts.sh`.

Measured baseline overhead before a project writes its first line of code (`greenfield` example):
- **Default session context (`AGENTS.md` + `.agent/NOTES.md` + `.agent/TASK.md`):** ~31.1 KB (`297` + `113` + `46` = `456` lines).
- **Pre-populated `.agent/` + `docs/adr/` scaffolding in `greenfield`:** 14 files totaling ~45.5 KB, excluding `AGENTS.md` (20.1 KB) and `init.sh` (6.0 KB).
- **Hub automation scripts on `main` (`.github/scripts/`):** ~8,400+ lines (~320 KB) across 14 scripts/tests, including retired swarm tooling (`verify-microcontract.sh`, `microcontract_parser.py`, `bootstrap-worktree.sh`, `test-e2e-orchestration.sh`) and 2,683 lines of Python governance auditor/migrator (`apply-governance-standards.py`, `audit-ecosystem-standards.py`).

---

## 2. Targeted Deep-Dive Findings

### 2.1 CI Coupling Chain (`check-branch-drift.sh` & `assert-starter-contracts.sh`)

Starter simplification cannot happen before relaxing the CI gatekeepers, because drift and contract assertions currently fail if any starter omits speculative contracts:

1. **`.github/scripts/check-branch-drift.sh` (479 lines):**
   - **Section 2 (lines 55–79):** Enforces byte-for-byte parity of `.agent/knowledge/000-schema.md` (4.2 KB) and `k-000-template.md` (1.4 KB) across all 6 branches.
   - **Section 2b (lines 81–101):** Enforces byte-for-byte parity of `.agent/hooks/README.md` and `.agent/skills/interface-testing/SKILL.md` (6.2 KB) across all 6 branches — including `baremetal`, `infra`, and `blackbox`.
   - **Section 3 (lines 103–132):** Enforces `.maestri/`, `.multigravity/`, `*.tsbuildinfo`, `.agent/.cache/`, `.worktrees/`, and `.harness/*` rules in `.gitignore` on all 6 branches.
   - **Section 4 (lines 134–149):** Requires `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL_FAST`, `LLM_MODEL_DEEP`, and `LLM_TIMEOUT_SECONDS` in `.env.example` on **all 6 branches** (including `baremetal` and `infra`).
   - **Sections 7–9 (lines 280–372):** Requires `.agent/NOTES.md` on all 6 branches to carry full tables for `Lead / Orchestrator`, `Worker / Implementer`, `Reviewer / Sentinel`, `Worktree Isolation`, `Multi-Account Quota Routing` (`select-profile.sh`, `remaining_fraction <= 0.05`), `Hermetic Agent Sandbox` (`Bubblewrap`, `Podman`, `audit-command-security.sh`), and `LLM Gateway & Virtual Model Routing` (`hydra_shared_net`, literal `LLM_MODEL_FAST`/`LLM_MODEL_DEEP` aliases).
   - **Section 10 (lines 374–417):** Enforces Invariant 7 (`7.1`–`7.4` for T3 Code preview/device MCPs and Vite/Playwright) in `.agent/INVARIANTS.md` and `AGENTS.md` triggers/DoD on all 6 branches.
   - **Section 11 (lines 419–457):** Enforces `Tier 1`, `Tier 2`, `dev-harness`, `.harness/queue/`, `files_read`, `files_edit`, and `Hermetic Skills & Context Contract` markers in `AGENTS.md` and `.agent/skills/README.md` across all 6 branches.

2. **`.github/scripts/assert-starter-contracts.sh` (477 lines):**
   - Calls `assert_multiagent_contracts` (lines 98–120) and `assert_interface_contracts` (lines 85–96) on every starter (`greenfield`, `brownfield`, `blackbox`, `infra`, `baremetal`).
   - Asserts `LLM_*` variables in `.env.example` for every starter including `baremetal` (lines 416–420) and `blackbox` (lines 267–271).
   - **Stale assertion bug (lines 161, 230, 289, 368, 440):** Still executes `need_grep AGENTS.md 'APPROVED' -qF` even though ADR `[11.2]` removed `APPROVED` workflow rules; it currently passes only by accident because `APPROVED` appears in the `// BAD:` Contrast Pair snippet (`- Status: APPROVED | Type: code ...`).

### 2.2 Hub Scripts & Docs Footprint (`main`)

| Component | Size / Lines | Current Role | YAGNI Assessment |
| :--- | :---: | :--- | :--- |
| `verify-microcontract.sh` + `microcontract_parser.py` + `tests/test_microcontract_rules.py` | 1,389+ lines (~51 KB) | Validates `[BATCH: Bx]`, `[PARALLEL: Wx]`, `Read:`/`Paths:`/`Verify:` | **Cut (Move/Retire):** Swarm-era validator already superseded by ADR `[11.2]` and listed in `TASK.md` Future Backlog. |
| `bootstrap-worktree.sh` + `test-e2e-orchestration.sh` | 804 lines (~29 KB) | Fast-link worktree bootstrap & e2e batch/wave test | **Cut (Move/Retire):** Owned by external runner (`dev-harness` / `template-agent-swarm`), listed in `TASK.md` Future Backlog. |
| `verify-llm-contract.sh` | 1,121 lines (~42 KB) | Static linter + HTTP probe for `hydra-llm-router` | **Cut / Extract:** Specific to projects using `hydra-llm-router`; does not belong in generic template CI. |
| `audit-command-security.sh` | 833 lines (~27 KB) | Regex command scanner for autonomous `Verify:` strings | **Review / Simplify or Cut:** Only meaningful for autonomous Tier 2 execution (`dev-harness`), not starter templates. |
| `apply-governance-standards.py` + `audit-ecosystem-standards.py` + `tests/test_interface_migration.py` | 2,683+ lines (~147 KB) | Mass-auditor and migrator enforcing the old bloated rubric | **Archive / Decouple from CI:** Migrates external repos toward contracts being pruned; keep out of core template CI or trim to minimal core checks. |
| `docs/{subagent-topology,worktree-isolation,agent-sandbox,llm-gateway}.md` | ~63 KB | Long-form architecture specs for Tier 2 / swarm / Hydra | **Cut / Externalize:** Belong to `dev-harness`, `template-agent-swarm`, or `hydra-llm-router` docs rather than `template-agent`. |
| `check-branch-drift.sh`, `test-branch-drift.sh`, `assert-starter-contracts.sh`, `test-all-starters.sh` | 1,406 lines (~53 KB) | Inter-branch drift and scaffolding smoke tests | **Keep & Simplify:** Core hub CI once trimmed to core invariants and per-branch domain checks. |

### 2.3 Starter `AGENTS.md`, `NOTES.md`, `.env.example`, and Domain Assets

1. **`AGENTS.md` bloat across starters:**
   - `greenfield`: 297 lines (20,101 bytes); `brownfield`: 218 lines (15,958 bytes); `blackbox`: 216 lines (15,571 bytes); `infra`: 228 lines (15,629 bytes); `baremetal`: 215 lines (15,914 bytes).
   - **Contrast Pairs (Section 10)** alone consume ~98 lines in `greenfield` (~33% of the file), duplicating rules already stated in Sections 1–9.
   - **Boilerplate sections** (`Consultative Dependency & Architectural Trade-offs`, `Dependency & Runtime Versioning`, generic `Docker` / `MCP` / `Stack` placeholders, and `dev-harness` Tier 2 instructions) add ~80 lines of non-universal guidance loaded on every prompt.

2. **`.env.example` bloat:**
   - Currently pre-fills `APP_ENV`, `APP_PORT`, `APP_SECRET_KEY`, `DATABASE_URL`, `REDIS_URL`, and 5 `LLM_*` variables on `main`/`greenfield`/`brownfield` (plus `LLM_*` appended onto `blackbox`, `infra`, and `baremetal`).
   - **Target state (confirmed):** Keep `.env.example` as a **clean, empty template** (header reminder to copy to `.env` and never commit secrets, with no speculative stack/LLM variables pre-populated). Starter-specific variables (if any, such as `compose.yaml.example` placeholders on `infra`) should only exist where directly wired to an included starter artifact, or be added during Task `[00.1]` setup.

3. **Domain Artifacts Worth Keeping vs. Pruning per Starter:**
   - **`greenfield`:** Keep `AGENTS.md` (lean), `.agent/TASK.md`, `.agent/NOTES.md` (lean), `.agent/ARCHIVE.md`, `docs/adr/decisions.md`, `.env.example` (clean), `.gitignore` (minimal), `init.sh`. Cut `.agent/ECOSYSTEM.md` as default (make opt-in `--with-ecosystem` instead of `--standalone` opt-out), `doop-canvas/SKILL.md`, `interface-testing/SKILL.md`, `000-schema.md` + `k-000-template.md`, `.agent/skills/000-template.md`, `.agent/hooks/`.
   - **`brownfield`:** Keep `install.sh` (including `--local-only` stealth mode), lean `AGENTS.md`, `.agent/INVARIANTS.md` (Chesterton's Fence only, without Invariant 7), `.agent/TASK.md` (Discovery `[00.1]`), `.agent/NOTES.md` (lean), `.agent/ARCHIVE.md`, `docs/adr/decisions.md`. Cut `doop-canvas/SKILL.md`, `interface-testing/SKILL.md`, `ECOSYSTEM.md` (make opt-in), `000-schema.md` + `k-000-template.md`, `.agent/hooks/`. Re-evaluate `k-001-characterization-test-state-leakage.md` (5.4 KB) as optional/removed unless characterization testing actually triggers it.
   - **`blackbox`:** Keep `.agent/ENDPOINTS.md` (1.2 KB — core domain contract), `.agent/skills/reverse-engineering/SKILL.md`, `tests/smoke.sh`, `init.sh`, and `.gitignore` rules (`*.har`, `tests/fixtures/real/`). Cut `LLM_*` vars, `interface-testing/SKILL.md`, `INVARIANTS.md` (Invariant 7), `NOTES.md` multi-agent/sandbox/LLM tables, `.agent/hooks/`, `000-schema.md` + `k-000-template.md`.
   - **`infra`:** Keep `.agent/SERVICES.md`, `compose.yaml.example`, `.agent/skills/compose-service/SKILL.md`, `init.sh`. Evaluate simplifying `docs/` (`docs/README.md`, `docs/architecture/000-template.md`, `docs/host/README.md`, `docs/incidents/000-template.md`, `docs/incidents/README.md` with mandatory YAML `author_type` frontmatter — ~14.5 KB of governance ceremony before the first container runs). Cut `ECOSYSTEM.md` default, `LLM_*` vars, `interface-testing/SKILL.md`, `INVARIANTS.md` (Invariant 7), `NOTES.md` multi-agent/sandbox/LLM tables, `.agent/hooks/`, `000-schema.md` + `k-000-template.md`.
   - **`baremetal`:** Keep `.agent/BASELINE.md`, `.agent/TUNINGS.md`, `.agent/INVARIANTS.md` (host subsystem fences only, without Invariant 7), `.agent/skills/baremetal-tuning/SKILL.md`, `benchmarks/` scripts, `tests/smoke.sh`, `init.sh`. Cut `LLM_*` vars, `interface-testing/SKILL.md`, `NOTES.md` multi-agent/sandbox/LLM tables, `.agent/hooks/`, `000-schema.md` + `k-000-template.md`.

---

## 3. Staged Pruning Plan (Execution Order)

To keep CI green at every step and prevent `check-branch-drift.sh` from blocking starter simplification:

1. **Phase 1 — Decouple CI Gatekeepers (`main`):**
   - Refactor `.github/scripts/check-branch-drift.sh` and `.github/scripts/test-branch-drift.sh` to enforce only core invariants (`AGENTS.md`, `.agent/TASK.md` lean checklist, `.agent/NOTES.md` heading ban, `docs/adr/decisions.md` single diary, `.env` / `!.env.example` gitignore safety, CLI flags on `init.sh` / `install.sh`, no agent attribution trailers).
   - Refactor `.github/scripts/assert-starter-contracts.sh` to remove `assert_multiagent_contracts`, `assert_interface_contracts`, `LLM_*` assertions, and the stale `APPROVED` grep.
2. **Phase 2 — Prune Hub Scripts & Spec Docs (`main`):**
   - Remove retired Tier 2 / swarm / Hydra tooling and specs (`verify-microcontract.sh`, `microcontract_parser.py`, `bootstrap-worktree.sh`, `test-e2e-orchestration.sh`, `tests/test_microcontract_rules.py`, `verify-llm-contract.sh`, `audit-command-security.sh`, `docs/{subagent-topology,worktree-isolation,agent-sandbox,llm-gateway}.md`), and decide final disposition of `apply-governance-standards.py` + `audit-ecosystem-standards.py` + `test_interface_migration.py` (remove or move out of CI).
   - Update `.github/workflows/ci.yml` accordingly.
3. **Phase 3 — Slim Down `main` Governance Baseline:**
   - Condense `AGENTS.md` and `.agent/NOTES.md` on `main`.
   - Clean `.env.example` (header comment + empty template) and `.gitignore` (remove `.maestri/`, `.multigravity/`, `.harness/*` if no longer mandated).
   - Remove `interface-testing/SKILL.md`, `.agent/hooks/`, and `knowledge/{000-schema,k-000-template}.md` from `main` default scaffolding.
4. **Phase 4 — Propagate Lean Baseline to All 5 Starter Branches:**
   - Apply targeted, atomic commits per branch (`greenfield`, `brownfield`, `blackbox`, `infra`, `baremetal`) with clean `.env.example`, lean `AGENTS.md` + `.agent/NOTES.md`, opt-in `ECOSYSTEM.md`, and removal of speculative skills/hooks/knowledge-templates.
   - Verify `init.sh` (`--with-ecosystem` if kept, instead of `--standalone`) and `install.sh` (`--local-only` stealth mode) fetch only the remaining files cleanly.
5. **Phase 5 — End-to-End Verification & Documentation Sync:**
   - Run full simplified CI suite (`check-branch-drift.sh`, `test-branch-drift.sh`, `test-all-starters.sh`, `git diff --check`).
   - Update `README.md`, `README.pt-br.md`, `CHANGELOG.md`, and append the YAGNI simplification ADR to `docs/adr/decisions.md`.

---

## 4. Wave 2 Pruning Scope (`[13.1]` — 2026-12-08)

Follow-up audit targeting remaining speculative scaffolding while explicitly preserving starter `AGENTS.md` baselines, `.agent/ARCHIVE.md`, and `baremetal/benchmarks/`:

- **`main`:** Remove `.maestri/roles/` (9 files, ~45.7 KB — external orchestration repo scope), retire `[11.1]` (`hydra-llm-router`) from `.agent/TASK.md`, and drop speculative `infra/docs/*` checks from `.github/scripts/assert-starter-contracts.sh`.
- **All 5 starters (`greenfield`, `brownfield`, `blackbox`, `infra`, `baremetal`):** Replace the 1.3 KB YAML-frontmatter `docs/adr/decisions.md` template with a minimal stub and concise best-practice guide (~0.5 KB), preserving the single-diary rule (never `.agent/adr/`).
- **`infra`:** Remove the 5 speculative `docs/` files (`docs/README.md`, `docs/architecture/000-template.md`, `docs/host/README.md`, `docs/incidents/000-template.md`, `docs/incidents/README.md` — ~14.5 KB) and pre-seeded `.agent/knowledge/k-001-*.md` / `k-002-*.md` (~10.2 KB), keeping inline rules for UID bind-mounts and probe log suppression in `AGENTS.md`, `SERVICES.md`, `compose.yaml.example`, and `compose-service/SKILL.md`.
- **`blackbox` & `baremetal`:** Remove pre-seeded `.agent/knowledge/k-*.md` cards (~5.5 KB on `blackbox`; ~5.8 KB on `baremetal`) while retaining `baremetal/benchmarks/`, `.agent/ARCHIVE.md`, and starter `AGENTS.md` files.
