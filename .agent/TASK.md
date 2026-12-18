# TASK.md — Current Task and Roadmap (Harvester)

> Defines WHAT needs to be done. Detailed history lives in `git log`.
> User requests during conversation take precedence — report discrepancies before acting.

---

## Active Task

### [00.1] Define Scraping Scope, Output Schema, and Tool Readiness

Configure the initial harvesting contract, verify browser/HTTP tooling, and adapt the prompt templates for your first target domain before dispatching any worker wave.

- [ ] Complete `.agent/SCOPE.md` with target domain, allowed/forbidden sources, coverage goals, and hard budget caps.
- [ ] Customize `schemas/output.schema.json` with domain-specific fields while keeping `source_url`, `extracted_at`, and `raw_evidence` required.
- [ ] Choose your execution harness in `.agent/TOOLS.md` (T3 Code, Codex, Antigravity, Maestri, or custom script), verify `agent-browser --version` / `agent-browser doctor` if browser scraping is required, and provision a local HTML-to-Markdown converter (`uv tool install trafilatura`, `uv tool install markitdown`, or `npm i -g defuddle` — falling back to `scripts/html_to_md.py` stdlib mode only if unavailable).
- [ ] Run `./tests/smoke.sh` and verify exit code 0.

---

## Completed Tasks Log

| Task | Title | Commit(s) | Date |
|---|---|---|---|
| [00.0] | Initialized Harvester repository (ADD) | [`0000000`] | 2026-12-18 |

---

## Backlog (Upcoming, in priority order)

- [ ] **[01.1]** Run single-target pilot wave (1–2 workers) and calibrate `max_steps` / output schema
- [ ] **[01.2]** Add deterministic post-processing validator & deduplicator for `data/results.jsonl`
- [ ] **[02.1]** Execute scoped multi-wave harvesting campaign within budget caps

---

## Release / Cycle Wrap-up (Not the next task)

Release/tag only with explicit human request. When triggered, the ID is `[99.1]`. Do not number feature, hygiene, or CI tasks as `99.x`. Do not calculate next task ID from this section.
