#!/usr/bin/env bash
# ==============================================================================
# Inter-Branch Governance & Drift Detection Script
# Audits core invariants and CLI standards across main and starter branches
# ==============================================================================
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT_DIR"

STARTER_BRANCHES=("greenfield" "brownfield" "blackbox" "harvester" "infra" "baremetal")
ALL_BRANCHES=("main" "${STARTER_BRANCHES[@]}")

resolve_ref() {
  local branch="$1"
  if git rev-parse --verify "refs/heads/$branch" >/dev/null 2>&1; then
    echo "refs/heads/$branch"
  elif git rev-parse --verify "refs/remotes/origin/$branch" >/dev/null 2>&1; then
    echo "refs/remotes/origin/$branch"
  elif git rev-parse --verify "$branch" >/dev/null 2>&1; then
    echo "$branch"
  else
    echo ""
  fi
}

ERRORS=0

fail() {
  echo "❌ $1" >&2
  ERRORS=$((ERRORS + 1))
}

echo "======================================================="
echo "🔍 Inter-Branch Governance & Drift Audit"
echo "======================================================="

# 1. Verify existence of all target branches
for branch in "${ALL_BRANCHES[@]}"; do
  ref="$(resolve_ref "$branch")"
  if [ -z "$ref" ]; then
    fail "Branch '$branch' could not be resolved in local or remote refs."
  fi
done

if [ $ERRORS -gt 0 ]; then
  echo "❌ Aborting audit due to unresolved branches." >&2
  exit 1
fi

# 2. Audit Core Safety Rules in .gitignore Across All Branches
MANDATORY_GITIGNORE_RULES=(
  ".env"
  "!.env.example"
  ".agent/scratch/"
  ".worktrees/"
)

echo "🔍 Verifying core .gitignore safety rules across all branches..."
for branch in "${ALL_BRANCHES[@]}"; do
  ref="$(resolve_ref "$branch")"
  gitignore_content="$(git show "$ref:.gitignore" 2>/dev/null || true)"
  if [ -z "$gitignore_content" ]; then
    fail "Branch '$branch' ($ref) is missing .gitignore."
    continue
  fi

  for rule in "${MANDATORY_GITIGNORE_RULES[@]}"; do
    if ! echo "$gitignore_content" | grep -Fx "$rule" >/dev/null; then
      fail "Branch '$branch' ($ref) .gitignore is missing mandatory safety rule: '$rule'."
    fi
  done
done

# 3. Audit Presence of .env.example Across All Branches
echo "🔍 Verifying presence of .env.example across all branches..."
for branch in "${ALL_BRANCHES[@]}"; do
  ref="$(resolve_ref "$branch")"
  if ! git cat-file -e "$ref:.env.example" 2>/dev/null; then
    fail "Branch '$branch' ($ref) is missing .env.example."
  fi
done

# 4. Audit CLI Installer Standardization
echo "🔍 Verifying CLI flags and usage standardization across installers..."

# 4a. Starters with init.sh
INIT_BRANCHES=("greenfield" "blackbox" "harvester" "infra" "baremetal")
for branch in "${INIT_BRANCHES[@]}"; do
  ref="$(resolve_ref "$branch")"
  init_content="$(git show "$ref:init.sh" 2>/dev/null || true)"
  if [ -z "$init_content" ]; then
    fail "Branch '$branch' ($ref) is missing init.sh."
    continue
  fi

  if ! bash -n <(echo "$init_content") >/dev/null 2>&1; then
    fail "Syntax error in init.sh on branch '$branch' ($ref)."
  fi

  if ! echo "$init_content" | grep 'Usage: init\.sh.*\[-y|--yes|-f|--force\]' >/dev/null; then
    fail "Branch '$branch' ($ref) init.sh usage string is not standardized to [-y|--yes|-f|--force]."
  fi

  if ! echo "$init_content" | grep '\-y|--yes|-f|--force)' >/dev/null; then
    fail "Branch '$branch' ($ref) init.sh does not parse -y|--yes|-f|--force."
  fi

  if ! echo "$init_content" | grep '\-h|--help)' >/dev/null; then
    fail "Branch '$branch' ($ref) init.sh does not parse -h|--help."
  fi

  if echo "$init_content" | grep -E 'mktemp[[:space:]]+-d[[:space:]]*$' >/dev/null; then
    fail "Branch '$branch' ($ref) init.sh uses non-portable 'mktemp -d' without explicit template."
  fi

  if ! echo "$init_content" | grep '👉 Next steps:' >/dev/null; then
    fail "Branch '$branch' ($ref) init.sh missing standardized '👉 Next steps:' header."
  fi

  if ! echo "$init_content" | grep 'Read AGENTS\.md, \.agent/TASK\.md' >/dev/null; then
    fail "Branch '$branch' ($ref) init.sh does not instruct agent to read AGENTS.md and .agent/TASK.md."
  fi

  if ! echo "$init_content" | grep 'Present your implementation plan for Task \[00\.1\]' >/dev/null; then
    fail "Branch '$branch' ($ref) init.sh does not instruct agent to present plan for Task [00.1]."
  fi
done

# 4b. Brownfield install.sh
BROWNFIELD_REF="$(resolve_ref "brownfield")"
install_content="$(git show "$BROWNFIELD_REF:install.sh" 2>/dev/null || true)"
if [ -z "$install_content" ]; then
  fail "Branch 'brownfield' ($BROWNFIELD_REF) is missing install.sh."
else
  if ! bash -n <(echo "$install_content") >/dev/null 2>&1; then
    fail "Syntax error in install.sh on branch 'brownfield' ($BROWNFIELD_REF)."
  fi

  if ! echo "$install_content" | grep 'Usage: install\.sh.*\[-y|--yes|-f|--force\]' >/dev/null; then
    fail "Branch 'brownfield' ($BROWNFIELD_REF) install.sh usage string is not standardized to [-y|--yes|-f|--force]."
  fi

  if ! echo "$install_content" | grep '\[-l|--local-only|--stealth\]' >/dev/null; then
    fail "Branch 'brownfield' ($BROWNFIELD_REF) install.sh usage string does not document stealth mode."
  fi

  if ! echo "$install_content" | grep '\-y|--yes|-f|--force)' >/dev/null; then
    fail "Branch 'brownfield' ($BROWNFIELD_REF) install.sh does not parse -y|--yes|-f|--force."
  fi

  if ! echo "$install_content" | grep '\-l|--local-only|--stealth)' >/dev/null; then
    fail "Branch 'brownfield' ($BROWNFIELD_REF) install.sh does not parse -l|--local-only|--stealth."
  fi

  if ! echo "$install_content" | grep '\-h|--help)' >/dev/null; then
    fail "Branch 'brownfield' ($BROWNFIELD_REF) install.sh does not parse -h|--help."
  fi

  if echo "$install_content" | grep -E 'mktemp[[:space:]]*$' >/dev/null; then
    fail "Branch 'brownfield' ($BROWNFIELD_REF) install.sh uses non-portable 'mktemp' without explicit template."
  fi

  if ! echo "$install_content" | grep '👉 Next steps:' >/dev/null; then
    fail "Branch 'brownfield' ($BROWNFIELD_REF) install.sh missing standardized '👉 Next steps:' header."
  fi

  if ! echo "$install_content" | grep 'Read AGENTS\.md, \.agent/TASK\.md, and \.agent/NOTES\.md\.' >/dev/null; then
    fail "Branch 'brownfield' ($BROWNFIELD_REF) install.sh does not instruct agent to read AGENTS.md, .agent/TASK.md, and .agent/NOTES.md."
  fi

  if ! echo "$install_content" | grep 'Present your implementation plan for Task \[00\.1\] Project Discovery and Context Mapping' >/dev/null; then
    fail "Branch 'brownfield' ($BROWNFIELD_REF) install.sh does not instruct agent to present plan for Task [00.1]."
  fi
fi

# 5. Audit Lean Checklist Contract in .agent/TASK.md Across Starters
echo "🔍 Verifying lean task checklist format in .agent/TASK.md across starters..."
for branch in "${STARTER_BRANCHES[@]}"; do
  ref="$(resolve_ref "$branch")"
  task_content="$(git show "$ref:.agent/TASK.md" 2>/dev/null || true)"
  if [ -z "$task_content" ]; then
    fail "Branch '$branch' ($ref) is missing .agent/TASK.md."
    continue
  fi

  for heading in '## Active Task' '## Completed Tasks Log' '## Backlog'; do
    if ! echo "$task_content" | grep -F "$heading" >/dev/null; then
      fail "Branch '$branch' ($ref) .agent/TASK.md missing '$heading' section."
    fi
  done

  if ! echo "$task_content" | grep -E '^- \[ \]' >/dev/null; then
    fail "Branch '$branch' ($ref) .agent/TASK.md missing '- [ ]' checklist items."
  fi

  if ! echo "$task_content" | grep -E '^\| Task \| Title \| Commit\(s\) \| Date \|' >/dev/null; then
    fail "Branch '$branch' ($ref) .agent/TASK.md missing 'Task | Title | Commit(s) | Date' log table."
  fi

  if echo "$task_content" | grep -E '\[(BATCH|PARALLEL): [A-Z][0-9x]+\]|^- \*\*(Status|Systems Involved|Action Type):\*\*|READY FOR PLANNING|\.agent/scratch/specs/' >/dev/null; then
    fail "Branch '$branch' ($ref) .agent/TASK.md contains Tier 2 orchestration ceremony."
  fi
done

# 6. Audit Core Invariants in .agent/NOTES.md Across All Branches
echo "🔍 Verifying core invariants in .agent/NOTES.md across all branches..."
for branch in "${ALL_BRANCHES[@]}"; do
  ref="$(resolve_ref "$branch")"
  notes_content="$(git show "$ref:.agent/NOTES.md" 2>/dev/null || true)"
  if [ -z "$notes_content" ]; then
    fail "Branch '$branch' ($ref) is missing .agent/NOTES.md."
    continue
  fi

  if ! echo "$notes_content" | grep -F 'docs/adr/decisions.md' >/dev/null; then
    fail "Branch '$branch' ($ref) .agent/NOTES.md missing single ADR diary link (docs/adr/decisions.md)."
  fi

  if echo "$notes_content" | grep -E '^##+ \[Task ' >/dev/null; then
    fail "Branch '$branch' ($ref) .agent/NOTES.md violates heading ban with task-specific heading."
  fi

  if echo "$notes_content" | grep -F '.agent/scratch/specs/' >/dev/null; then
    fail "Branch '$branch' ($ref) .agent/NOTES.md still references removed '.agent/scratch/specs/' anchors."
  fi
done

# 7. Audit Core Governance Directives in AGENTS.md Across All Branches
echo "🔍 Verifying core governance directives in AGENTS.md across all branches..."
for branch in "${ALL_BRANCHES[@]}"; do
  ref="$(resolve_ref "$branch")"
  agents="$(git show "$ref:AGENTS.md" 2>/dev/null || true)"
  if [ -z "$agents" ]; then
    fail "Branch '$branch' ($ref) is missing AGENTS.md."
    continue
  fi

  for marker in '.agent/TASK.md' '.agent/NOTES.md' 'docs/adr/decisions.md' 'No Agent Attribution Trailers' 'Co-Authored-By' 'Hermetic Skills'; do
    if ! printf '%s\n' "$agents" | grep -F -- "$marker" >/dev/null; then
      fail "Branch '$branch' ($ref) AGENTS.md missing core directive marker '$marker'."
    fi
  done

  if printf '%s\n' "$agents" | grep -E 'Ephemeral Feature Specs|\*\*Sequential Sub-Task Batching|\*\*Pre-Approved' >/dev/null; then
    fail "Branch '$branch' ($ref) AGENTS.md still carries removed batch/spec-anchor/pre-approved workflow rules."
  fi
done

echo "======================================================="
if [ $ERRORS -gt 0 ]; then
  echo "❌ Drift audit failed with $ERRORS error(s)." >&2
  exit 1
else
  echo "✅ Inter-branch governance audit passed with 0 drift detected."
  exit 0
fi
