#!/usr/bin/env bash
# ==============================================================================
# Harvester Smoke Test Runner
# Asserts presence and baseline validity of multi-agent scraping contracts.
# ==============================================================================
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

REQUIRED_FILES=(
  "AGENTS.md"
  ".agent/SCOPE.md"
  ".agent/TOOLS.md"
  ".agent/TASK.md"
  ".agent/NOTES.md"
  ".agent/ARCHIVE.md"
  ".agent/skills/agentic-scraping/SKILL.md"
  ".agent/prompts/orchestrator.md"
  ".agent/prompts/worker-browser.md"
  ".agent/prompts/worker-http.md"
  "schemas/output.schema.json"
  "docs/adr/decisions.md"
  ".env.example"
  ".gitignore"
)

echo "🔍 Verifying harvester contract files..."
for file in "${REQUIRED_FILES[@]}"; do
  if [ ! -f "$file" ]; then
    echo "❌ Missing required file: $file" >&2
    exit 1
  fi
done

echo "🔍 Checking shell script syntax with bash -n..."
for script in "tests/smoke.sh"; do
  bash -n "$script" || {
    echo "❌ Syntax error in $script" >&2
    exit 1
  }
done

echo "🔍 Validating JSON syntax of schemas/output.schema.json..."
if command -v python3 >/dev/null 2>&1; then
  python3 -m json.tool "schemas/output.schema.json" >/dev/null
elif command -v jq >/dev/null 2>&1; then
  jq empty "schemas/output.schema.json"
elif command -v node >/dev/null 2>&1; then
  node -e 'JSON.parse(require("fs").readFileSync("schemas/output.schema.json", "utf8"))'
else
  echo "⚠️  No JSON validator (python3/jq/node) found; skipping JSON syntax check."
fi

echo "✅ All harvester smoke checks passed."
