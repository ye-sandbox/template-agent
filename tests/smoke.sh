#!/usr/bin/env bash
# ==============================================================================
# Harvester Smoke Test Runner
# Asserts presence, schema validity, and MCP queue server E2E behavior.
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
  ".agent/prompts/scouter.md"
  ".agent/prompts/worker-browser.md"
  ".agent/prompts/worker-http.md"
  "scripts/harvester_mcp.py"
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

echo "🔍 Validating JSON syntax and MCP queue server..."
if command -v python3 >/dev/null 2>&1; then
  python3 -m json.tool "schemas/output.schema.json" >/dev/null
  python3 -m py_compile "scripts/harvester_mcp.py"
  python3 - "$ROOT_DIR" <<'PY'
import json
import subprocess
import sys
import tempfile
from pathlib import Path

root = Path(sys.argv[1])
with tempfile.TemporaryDirectory(prefix="harvester-mcp-smoke.") as tmp:
    tmp_path = Path(tmp)
    db_path = tmp_path / "harvester.db"
    schema_path = root / "schemas" / "output.schema.json"
    requests = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {
                "name": "queue_enqueue",
                "arguments": {
                    "items": [
                        {"url": "https://Example.com/dir/?utm_source=x&b=2&a=1", "tier_hint": "http"},
                        {"url": "https://example.com/dir?a=1&b=2"},
                        {"url": "https://example.com/other", "tier_hint": "http"},
                    ]
                },
            },
        },
        {
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {"name": "queue_claim", "arguments": {"worker_id": "w1", "tier": "http"}},
        },
        {
            "jsonrpc": "2.0",
            "id": 5,
            "method": "tools/call",
            "params": {"name": "queue_claim", "arguments": {"worker_id": "w2", "tier": "http"}},
        },
        {
            "jsonrpc": "2.0",
            "id": 6,
            "method": "tools/call",
            "params": {
                "name": "results_submit",
                "arguments": {
                    "task_id": 1,
                    "records": [
                        {
                            "id": "rec-1",
                            "domain": "example.com",
                            "source_url": "https://example.com/dir?a=1&b=2",
                            "extracted_at": "2026-12-18T12:00:00Z",
                            "raw_evidence": "Clinic Alpha - Phone 555-0100",
                            "data": {"name": "Clinic Alpha"},
                        }
                    ],
                },
            },
        },
        {
            "jsonrpc": "2.0",
            "id": 7,
            "method": "tools/call",
            "params": {"name": "queue_release", "arguments": {"task_id": 1, "status": "done"}},
        },
        {
            "jsonrpc": "2.0",
            "id": 8,
            "method": "tools/call",
            "params": {"name": "queue_status", "arguments": {}},
        },
        {
            "jsonrpc": "2.0",
            "id": 9,
            "method": "tools/call",
            "params": {"name": "export_report", "arguments": {"format": "jsonl", "output_path": "out.jsonl"}},
        },
    ]
    proc = subprocess.run(
        [sys.executable, str(root / "scripts" / "harvester_mcp.py"), "--root", str(tmp_path), "--db", str(db_path), "--schema", str(schema_path)],
        input="\n".join(json.dumps(r) for r in requests) + "\n",
        text=True,
        capture_output=True,
        check=True,
    )
    responses = {r["id"]: r["result"] for r in (json.loads(line) for line in proc.stdout.splitlines() if line.strip())}
    tool_names = {t["name"] for t in responses[2]["tools"]}
    assert tool_names == {"queue_enqueue", "queue_claim", "results_submit", "queue_release", "queue_status", "export_report"}, tool_names
    enq = json.loads(responses[3]["content"][0]["text"])
    assert enq["enqueued"] == 2 and enq["duplicates"] == 1, enq
    c1 = json.loads(responses[4]["content"][0]["text"])
    c2 = json.loads(responses[5]["content"][0]["text"])
    assert c1["claimed"] is True and c2["claimed"] is False, (c1, c2)  # domain lock active
    sub = json.loads(responses[6]["content"][0]["text"])
    assert sub["accepted"] == 1 and sub["total_valid"] == 1, sub
    st = json.loads(responses[8]["content"][0]["text"])
    assert st["queue"]["done"] == 1 and st["queue"]["pending"] == 1 and st["unique_results"] == 1, st
    exp = json.loads(responses[9]["content"][0]["text"])
    assert exp["exported_records"] == 1 and (tmp_path / "out.jsonl").exists(), exp
PY
elif command -v jq >/dev/null 2>&1; then
  jq empty "schemas/output.schema.json"
elif command -v node >/dev/null 2>&1; then
  node -e 'JSON.parse(require("fs").readFileSync("schemas/output.schema.json", "utf8"))'
else
  echo "⚠️  No JSON validator (python3/jq/node) found; skipping JSON syntax check."
fi

echo "✅ All harvester smoke checks passed."
