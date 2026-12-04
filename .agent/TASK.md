# TASK.md — Current Task and Roadmap (Blackbox)

> Defines WHAT needs to be done. Detailed history lives in `git log`.
> User requests during conversation take precedence — report discrepancies before acting.

---

## Active Task

### [00.1] Environment Setup and Authentication/Session Mapping

Perform initial reconnaissance on the target system, isolate the session/auth mechanism, define required environment variables in `.env`, and document global attributes in `.agent/ENDPOINTS.md`.

- [ ] Authentication mechanism and session lifecycle identified (cookies, CSRF tokens, required headers).
- [ ] `.env.example` populated with non-secret template keys required by the target integration.
- [ ] Section 1 (Global Context) of `.agent/ENDPOINTS.md` completed.
- [ ] Test harness configured for project stack (e.g., `pytest`, `npm test`, `cargo test`, `go test`) and `./tests/smoke.sh` verified.
- [ ] Reproducible minimal cURL call for login or session verification tested successfully.
- [ ] `README.md` updated if setup instructions changed.

---

## Completed Tasks Log

| Task | Title | Commit(s) | Date |
|---|---|---|---|
| [00.0] | Initialized Blackbox repository (ADD) | [`0000000`] | 2026-09-04 |

---

## Backlog (Upcoming, in priority order)

- [ ] **[00.2]** Map and dissect the first business endpoint in `.agent/ENDPOINTS.md`
- [ ] **[01.1]** Implement resilient HTTP client with session, retry, and backoff
- [ ] **[01.2]** Create mocked fixtures and hermetic test suite
- [ ] **[02.1]** Implement data extraction pipeline and DOM/JSON parser

---

## Release / Cycle Wrap-up (Not the next task)

Release/tag only with explicit human request. When triggered, the ID is `[99.1]`. Do not number feature, hygiene, or CI tasks as `99.x`. Do not calculate next task ID from this section.
