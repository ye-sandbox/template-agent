# INVARIANTS.md — System Invariants and Untouchable Rules

> **Chesterton's Fence Principle:** Never remove a rule, filter, or unusual piece of code until you understand why it was put there.

---

## 1. Branch Isolation & Repository Invariants

- **Zero Cross-Branch Merges:** Starters exist as disjoint roots on specialized branches (`main`, `greenfield`, `brownfield`, `blackbox`, `harvester`, `infra`, `baremetal`). Merging across template branches is strictly forbidden (`[P0]`). Propagation is performed exclusively via atomic cherry-picking or selective file checkout (`git checkout <branch> -- <path>`).
- **Clean Starter Roots:** Template starter files must never be placed directly on `main`. `main` is exclusively the governance and documentation hub.

## 2. ADR Consolidation & Documentation Invariants

- **Single ADR Diary:** All architectural decisions must append to `docs/adr/decisions.md`. Prohibit creating individual ADR files or separate `.agent/adr/` directories (`[P1]`).
- **Heading Ban in `NOTES.md`:** `NOTES.md` must never contain task-specific headings (`## [Task XX.Y]`). Task history lives in `git log` and `.agent/ARCHIVE.md`.

## 3. Security & Blast Radius Invariants

- **Destructive Command Ban:** `git push --force`, `git reset --hard`, and `git clean -fd` are prohibited without explicit human authorization.
- **Credential Hygiene:** Credentials, private tokens, and real `.env` contents must never be staged, committed, or exposed.

## 4. Telemetry & Log Suppression Invariants

- **Healthcheck Probe Suppression:** High-frequency HTTP 200 healthcheck pings (`/health`, `/healthz`) must be filtered from production access logs and ingestion pipelines to prevent log store flooding.
