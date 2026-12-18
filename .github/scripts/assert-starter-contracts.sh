#!/usr/bin/env bash
# Assert scaffolding + core domain contracts on a generated starter.
# Usage: assert-starter-contracts.sh <greenfield|greenfield-ecosystem|brownfield|brownfield-stealth|blackbox|harvester|infra|baremetal> <dir>
set -euo pipefail

KIND="${1:-}"
ROOT="${2:-}"

if [ -z "$KIND" ] || [ -z "$ROOT" ] || [ ! -d "$ROOT" ]; then
  echo "Usage: $0 <greenfield|greenfield-ecosystem|brownfield|brownfield-stealth|blackbox|infra|baremetal> <generated-dir>" >&2
  exit 2
fi

fail() {
  echo "❌ [$KIND] $*" >&2
  exit 1
}

need_file() {
  [ -f "$ROOT/$1" ] || fail "missing file: $1"
}

need_dir() {
  [ -d "$ROOT/$1" ] || fail "missing directory: $1"
}

need_absent() {
  [ ! -e "$ROOT/$1" ] || fail "must not exist: $1"
}

need_grep() {
  local file="$1" pattern="$2" flags="${3:--qE}"
  grep $flags -- "$pattern" "$ROOT/$file" >/dev/null || fail "expected /$pattern/ in $file"
}

need_one_commit() {
  local count
  count="$(git -C "$ROOT" rev-list --count HEAD)"
  [ "$count" -eq 1 ] || fail "expected exactly 1 git commit, got $count"
}

need_clean_smoke_test() {
  if [ -f "$ROOT/package.json" ]; then
    ( cd "$ROOT" && npm test ) || fail "smoke test failed via npm test in $ROOT"
  fi
}

assert_product_readme() {
  need_file README.md
  need_absent README.pt-br.md
  if [ ! -s "$ROOT/README.md" ]; then
    fail "README.md must not be empty"
  fi
  if [ "$(wc -l < "$ROOT/README.md")" -gt 10 ]; then
    fail "pre-mvp README.md stub must be <= 10 lines"
  fi
  if grep -qE '^## |^```mermaid|CI-pending' "$ROOT/README.md"; then
    fail "pre-mvp README.md stub must not contain sections, Mermaid diagrams, or placeholder badges"
  fi
  if grep -qE 'Agent-Driven Development \(ADD\) Template|Option 1: Automated One-Liner|\[PROJECT_NAME\]|<project-name>|curl .*/init\.sh' "$ROOT/README.md"; then
    fail "template instructional README leaked into generated product repository"
  fi
}

assert_task_lean() {
  need_grep .agent/TASK.md '^- \[ \]' -qE
  need_grep .agent/TASK.md 'Task | Title | Commit(s) | Date' -qF
  need_grep .agent/TASK.md '## Backlog' -qF
  if grep -qE '\[(BATCH|PARALLEL): |READY FOR PLANNING|Action Type|Systems Involved' "$ROOT/.agent/TASK.md"; then
    fail "orchestration ceremony leaked into .agent/TASK.md"
  fi
}

assert_core_governance() {
  need_file AGENTS.md
  need_dir .agent
  need_file docs/adr/decisions.md
  need_file .agent/TASK.md
  need_file .agent/NOTES.md
  need_file .agent/ARCHIVE.md
  need_absent .agent/adr
  need_grep AGENTS.md '.agent/TASK.md' -qF
  need_grep AGENTS.md '.agent/NOTES.md' -qF
  need_grep AGENTS.md 'docs/adr/decisions.md' -qF
  need_grep AGENTS.md 'Technical English' -qiF
  need_grep AGENTS.md 'No Agent Attribution Trailers' -qF
  need_grep AGENTS.md 'Hermetic Skills' -qF
  need_grep AGENTS.md 'circuit breaker' -qiE
  need_grep .agent/NOTES.md 'docs/adr/decisions.md' -qF
  need_grep .agent/NOTES.md 'Task XX.Y' -qiF
  assert_task_lean
}

assert_greenfield_base() {
  assert_core_governance
  need_grep .agent/TASK.md '### \[00\.1\] Project Bootstrap & Stack Setup' -qE
  if grep -qF 'Task [XX.Y]' "$ROOT/.agent/TASK.md"; then
    fail "unresolved Task [XX.Y] placeholder found in .agent/TASK.md"
  fi
  need_dir .git
  need_absent init.sh
  need_one_commit
  need_clean_smoke_test
  assert_product_readme
  need_file .env.example
  if grep -qE '^(LLM_BASE_URL|LLM_MODEL_FAST|LLM_MODEL_DEEP)=' "$ROOT/.env.example"; then
    fail "speculative LLM_* variables leaked into .env.example"
  fi
  need_file .gitignore
  need_grep .gitignore '.env' -qF
  need_grep .gitignore '!.env.example' -qF
  need_grep .gitignore '.agent/scratch/' -qF
  need_grep .gitignore '.worktrees/' -qF
  if grep -qiE 'Checklist de adaptação|Adaptation checklist' "$ROOT/AGENTS.md"; then
    fail "adaptation checklist leaked into generated AGENTS.md"
  fi
}

assert_greenfield() {
  assert_greenfield_base
  need_absent .agent/ECOSYSTEM.md
  if grep -qF '.agent/ECOSYSTEM.md' "$ROOT/AGENTS.md"; then
    fail ".agent/ECOSYSTEM.md reference found in AGENTS.md for default standalone mode"
  fi
}

assert_greenfield_ecosystem() {
  assert_greenfield_base
  need_file .agent/ECOSYSTEM.md
  need_grep AGENTS.md '.agent/ECOSYSTEM.md' -qF
  need_grep .agent/ECOSYSTEM.md 'Repository Topology Matrix' -qF
}

assert_brownfield() {
  assert_core_governance
  need_absent .agent/ECOSYSTEM.md
  need_file .agent/INVARIANTS.md
  need_grep .agent/INVARIANTS.md 'Chesterton' -qF
  need_grep .agent/TASK.md '### \[00\.1\] Project Discovery and Context Mapping' -qE
  need_grep AGENTS.md '.agent/INVARIANTS.md' -qF
  need_grep AGENTS.md 'characteriz|caracteriza' -qiE
  need_grep AGENTS.md 'git push' -qiF
}

assert_brownfield_stealth() {
  assert_brownfield
  need_grep AGENTS.md 'Enterprise / Local-Only Mode Active' -qF
  need_grep AGENTS.md 'NEVER STAGE OR COMMIT' -qF
  need_file .git/info/exclude
  need_grep .git/info/exclude '^/AGENTS.md$' -qE
  need_grep .git/info/exclude '^/\.agent/$' -qE
  local status_output
  status_output="$(git -C "$ROOT" status --porcelain)"
  [ -z "$status_output" ] || fail "git status is not clean in stealth mode: $status_output"
}

assert_blackbox() {
  assert_core_governance
  need_file .agent/ENDPOINTS.md
  need_file .agent/skills/reverse-engineering/SKILL.md
  need_grep .agent/TASK.md '### \[00\.1\] Environment Setup and Authentication/Session Mapping' -qE
  need_absent package.json
  need_absent tests/smoke.test.js
  need_file tests/smoke.sh
  [ -x "$ROOT/tests/smoke.sh" ] || fail "tests/smoke.sh is not executable"
  need_file .env.example
  need_file .gitignore
  need_dir .git
  need_absent init.sh
  need_one_commit
  assert_product_readme
  need_grep AGENTS.md 'git push' -qiF
  need_grep AGENTS.md 'fixture' -qiE
  need_grep AGENTS.md './tests/smoke.sh' -qF
  ( cd "$ROOT" && ./tests/smoke.sh ) || fail "smoke test failed via ./tests/smoke.sh in $ROOT"
  need_grep .gitignore '.env' -qF
  need_grep .gitignore '!.env.example' -qF
  need_grep .gitignore '.agent/scratch/' -qF
  need_grep .gitignore '.worktrees/' -qF
  need_grep .gitignore '*.har' -qF
  need_grep .gitignore 'tests/fixtures/real/' -qF
  need_grep .agent/ENDPOINTS.md '$TARGET_SESSION_COOKIE' -qF
  if grep -RIE --exclude-dir=.git 'eyJ[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]+\.' "$ROOT"; then
    fail "JWT-like token found in scaffold"
  fi
}

assert_harvester() {
  assert_core_governance
  need_file .agent/SCOPE.md
  need_file .agent/TOOLS.md
  need_file .agent/skills/agentic-scraping/SKILL.md
  need_file .agent/prompts/orchestrator.md
  need_file .agent/prompts/scouter.md
  need_file .agent/prompts/worker-browser.md
  need_file .agent/prompts/worker-http.md
  need_file .agent/prompts/curator.md
  need_file scripts/harvester_mcp.py
  need_file scripts/html_to_md.py
  need_file schemas/output.schema.json
  need_grep .agent/SCOPE.md 'curator_volume_threshold' -qF
  need_grep .agent/TASK.md '### \[00\.1\] Define Scraping Scope, Output Schema, and Tool Readiness' -qE
  need_absent package.json
  need_absent tests/smoke.test.js
  need_file tests/smoke.sh
  [ -x "$ROOT/tests/smoke.sh" ] || fail "tests/smoke.sh is not executable"
  need_file .env.example
  if grep -qE '^(LLM_BASE_URL|LLM_MODEL_FAST|LLM_MODEL_DEEP)=' "$ROOT/.env.example"; then
    fail "speculative LLM_* variables leaked into .env.example"
  fi
  need_file .gitignore
  need_dir .git
  need_absent init.sh
  need_one_commit
  assert_product_readme
  need_grep AGENTS.md 'git push' -qiF
  need_grep AGENTS.md 'agent-browser --session' -qF
  need_grep AGENTS.md './tests/smoke.sh' -qF
  ( cd "$ROOT" && ./tests/smoke.sh ) || fail "smoke test failed via ./tests/smoke.sh in $ROOT"
  need_grep .gitignore '.env' -qF
  need_grep .gitignore '!.env.example' -qF
  need_grep .gitignore '.agent/scratch/' -qF
  need_grep .gitignore '.worktrees/' -qF
  need_grep .gitignore 'data/' -qF
  need_grep .gitignore '*.har' -qF
  need_grep .gitignore 'cookies.txt' -qF
  need_grep .agent/SCOPE.md 'max_waves' -qF
  need_grep .agent/SCOPE.md 'scout_target_queue_size' -qF
  need_grep .agent/prompts/worker-browser.md 'queue_claim' -qF
  need_grep .agent/prompts/worker-browser.md 'close' -qF
  need_grep .agent/prompts/worker-http.md 'html_to_md.py' -qF
}

assert_infra() {
  assert_core_governance
  need_file .agent/SERVICES.md
  need_file .agent/skills/compose-service/SKILL.md
  need_grep .agent/TASK.md '### \[00\.1\] Map Topology and Provision Baseline Services' -qE
  need_file .env.example
  need_file .gitignore
  need_grep .gitignore '.env' -qF
  need_grep .gitignore '!.env.example' -qF
  need_grep .gitignore '.agent/scratch/' -qF
  need_grep .gitignore '.worktrees/' -qF
  need_file compose.yaml.example
  need_dir docs/adr
  need_absent docs/README.md
  need_absent docs/incidents
  need_absent docs/architecture
  need_absent docs/host
  need_dir .git
  need_absent init.sh
  need_one_commit
  assert_product_readme
  need_grep AGENTS.md 'down -v' -qF
  need_grep AGENTS.md ':latest' -qF
  need_grep AGENTS.md 'healthcheck' -qF
  need_grep .agent/skills/compose-service/SKILL.md 'healthz' -qF
  need_grep .agent/skills/compose-service/SKILL.md 'Probe Log Discarding' -qF
  local healthcheck_count
  healthcheck_count="$(grep -c '^    healthcheck:' "$ROOT/compose.yaml.example" || true)"
  [ "$healthcheck_count" -ge 2 ] || fail "expected at least 2 healthchecks in compose.yaml.example, got $healthcheck_count"
  if grep -qE 'image:[[:space:]]*[^[:space:]]+:latest' "$ROOT/compose.yaml.example"; then
    fail ":latest image tag found in compose.yaml.example"
  fi
  if command -v docker >/dev/null 2>&1 && docker compose version >/dev/null 2>&1; then
    docker compose --env-file "$ROOT/.env.example" -f "$ROOT/compose.yaml.example" config --quiet
  else
    echo "⚠️  docker compose command not available; skipping compose config validation on $(uname -s)"
  fi
}

assert_baremetal() {
  assert_core_governance
  need_file .agent/BASELINE.md
  need_file .agent/INVARIANTS.md
  need_grep .agent/INVARIANTS.md 'Chesterton' -qF
  need_file .agent/TUNINGS.md
  need_file .agent/skills/baremetal-tuning/SKILL.md
  need_grep .agent/TASK.md '### \[00\.1\] Baseline System Audit & Performance Discovery' -qE
  need_absent package.json
  need_absent tests/smoke.test.js
  need_file tests/smoke.sh
  [ -x "$ROOT/tests/smoke.sh" ] || fail "tests/smoke.sh is not executable"
  need_file benchmarks/README.md
  need_dir benchmarks/scripts
  need_file benchmarks/scripts/bench-cpu.sh
  need_file benchmarks/scripts/bench-io.sh
  need_file benchmarks/scripts/bench-latency.sh
  need_file benchmarks/scripts/monitor-thermals.sh
  need_file benchmarks/scripts/stream-telemetry.sh
  [ -x "$ROOT/benchmarks/scripts/stream-telemetry.sh" ] || fail "benchmarks/scripts/stream-telemetry.sh is not executable"
  need_file .env.example
  need_file .gitignore
  need_dir .git
  need_absent init.sh
  need_one_commit
  assert_product_readme
  need_grep AGENTS.md 'Rollback-First' -qiE
  need_grep AGENTS.md 'sudo' -qiF
  need_grep AGENTS.md './tests/smoke.sh' -qF
  ( cd "$ROOT" && ./tests/smoke.sh ) || fail "smoke test failed via ./tests/smoke.sh in $ROOT"
  need_grep .gitignore '.env' -qF
  need_grep .gitignore '!.env.example' -qF
  need_grep .gitignore '.agent/scratch/' -qF
  need_grep .gitignore '.worktrees/' -qF
  need_grep .gitignore '.backups/' -qF
  need_grep .gitignore 'benchmarks/runs/' -qF
  need_grep .gitignore '*.raw' -qF
  need_grep .agent/TUNINGS.md 'Registry' -qiE
  need_grep .agent/BASELINE.md 'Baseline' -qiE
}

case "$KIND" in
  greenfield) assert_greenfield ;;
  greenfield-ecosystem) assert_greenfield_ecosystem ;;
  brownfield) assert_brownfield ;;
  brownfield-stealth) assert_brownfield_stealth ;;
  blackbox) assert_blackbox ;;
  harvester) assert_harvester ;;
  infra) assert_infra ;;
  baremetal) assert_baremetal ;;
  *)
    echo "Unknown starter kind: $KIND" >&2
    exit 2
    ;;
esac

echo "✅ $KIND starter contracts passed ($ROOT)"
