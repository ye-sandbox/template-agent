# TASK.md — Tasks and Roadmap for Legacy Codebase

> Defines WHAT needs to be done. Detailed history lives in `git log`.
> Begins with the **Discovery Protocol (Task 00.1)** so the codebase is audited before edits.

---

## Active Task

### [00.1] Project Discovery and Context Mapping (Discovery)

Audit the existing repository to map the real stack, build/run scripts, test suite, entrypoints, and environment variables, populating `AGENTS.md` with accurate data.

- [ ] Inspect dependency manifests (`package.json`, `pyproject.toml`, `go.mod`, etc.) and record languages, versions, and package managers in `AGENTS.md`.
- [ ] Identify and verify actual validation commands (test runner, linter, build) in `AGENTS.md`.
- [ ] Inspect current test suite status (passing vs. known failures).
- [ ] Map primary application entrypoints (routes, workers, CLI scripts, schedulers).
- [ ] Audit environment variables and alignment with `.env.example`.
- [ ] Document initial quirks or legacy constraints in `.agent/INVARIANTS.md`.
- [ ] Verify `README.md` accurately reflects real entrypoints and commands.

---

## Completed Tasks Log

| Task | Title | Commit(s) | Date |
|---|---|---|---|
| [00.0] | Injected brownfield template into legacy codebase | [`0000000`] | [YYYY-MM-DD] |

---

## Backlog (Upcoming, in priority order)

- [ ] **[01.1]** [First business task, bugfix, or characterization suite]
- [ ] **[01.2]** [Subsequent task]

---

## Release / Cycle Wrap-up (Not the next task)

Release/tag only with explicit human request. When triggered, the ID is `[99.1]`. Do not number feature, hygiene, or CI tasks as `99.x`. Do not calculate next task ID from this section.
