# NOTES.md — Hub Decisions, Context, and Contracts

> Stores the WHY. The WHAT lives in `git log` / `.agent/TASK.md`.
> Historical architectural decisions live in [`docs/adr/decisions.md`](../docs/adr/decisions.md).

---

## Usage Guidelines

1. Read before planning. Decisions here take precedence over unstated defaults.
2. Record only active contracts, trade-offs, gotchas, and deliberate technical debt.
3. Architectural decisions belong in [`docs/adr/decisions.md`](../docs/adr/decisions.md).
4. **CRITICAL INVARIANT:** NEVER create task-specific headings (e.g., `## [Task XX.Y] Description`) in `NOTES.md`. Task history lives in `git log` and `.agent/ARCHIVE.md`.

---

## Active Contracts

| Contract | Scope | Invariant / Source of Truth |
|---|---|---|
| **Inter-Branch Drift Audit** | `main` + 6 starters | [`.github/scripts/check-branch-drift.sh`](../.github/scripts/check-branch-drift.sh) |
| **Starter Scaffolding E2E** | 6 starters (`init.sh` / `install.sh`) | [`.github/scripts/test-all-starters.sh`](../.github/scripts/test-all-starters.sh) & [`assert-starter-contracts.sh`](../.github/scripts/assert-starter-contracts.sh) |

---

## Pitfalls & Gotchas

- **`curl | bash` in `install.sh` / `init.sh`:** Never read confirmation from stdin; use `/dev/tty` or `-y`.
- **Cherry-pick, never merge:** Distinct root filetrees across branches; merging pollutes starters.
- **Starter CI:** The CI job on `main` reads starter branches directly (`git show origin/<branch>:...`) — requires `fetch-depth: 0`.
- **Brownfield `install.sh`:** Does not overwrite `.gitignore` or `.env.example` — existing projects already manage them.
- **Git History Purge:** Historical purge executed across pre-existing branches on 2026-10-28 using `git-filter-repo` with identity `Antigravity Lead <lead@template-hub.internal>`.
- **Circuit Breaker Threshold:** General development starters (`main`, `greenfield`, `brownfield`) use 3 consecutive identical failures; sensitive starters (`blackbox`, `harvester`, `infra`, `baremetal`) enforce 2 consecutive failures to prevent IP bans or host/daemon disruption.
