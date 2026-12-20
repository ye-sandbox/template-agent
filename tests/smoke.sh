#!/usr/bin/env bash
# ==============================================================================
# Harvester Smoke Test Runner
# Asserts presence, schema validity, and MCP queue/telemetry server E2E behavior.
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
  ".agent/prompts/curator.md"
  "scripts/harvester_mcp.py"
  "scripts/html_to_md.py"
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

echo "🔍 Validating JSON syntax and MCP queue/telemetry server..."
if command -v python3 >/dev/null 2>&1; then
  python3 -m json.tool "schemas/output.schema.json" >/dev/null
  python3 -m py_compile "scripts/harvester_mcp.py" "scripts/html_to_md.py"
  python3 - "$ROOT_DIR" <<'PY'
import csv
import json
import subprocess
import sys
import tempfile
from pathlib import Path

root = Path(sys.argv[1])
project_schema = json.loads((root / "schemas" / "output.schema.json").read_text(encoding="utf-8"))
missing_provenance = {"id", "domain", "source_url", "extracted_at", "raw_evidence", "data"} - set(
    project_schema.get("required", [])
)
assert not missing_provenance, f"Project schema missing required provenance keys: {sorted(missing_provenance)}"

with tempfile.TemporaryDirectory(prefix="harvester-mcp-smoke.") as tmp:
    tmp_path = Path(tmp)
    db_path = tmp_path / "harvester.db"
    schema_path = tmp_path / "smoke.schema.json"
    schema_path.write_text(
        json.dumps(
            {
                "type": "object",
                "required": ["id", "domain", "source_url", "extracted_at", "raw_evidence", "data"],
                "properties": {
                    "id": {"type": "string", "minLength": 1},
                    "domain": {"type": "string", "minLength": 1},
                    "source_url": {"type": "string", "format": "uri"},
                    "extracted_at": {"type": "string", "format": "date-time"},
                    "raw_evidence": {"type": "string", "minLength": 1},
                    "data": {"type": "object", "additionalProperties": True},
                },
                "additionalProperties": False,
            }
        ),
        encoding="utf-8",
    )
    requests = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "wave_start", "arguments": {"phase": "harvest", "workers_dispatched": 2}},
        },
        {
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {
                "name": "queue_enqueue",
                "arguments": {
                    "scouter_id": "s1",
                    "wave_id": 1,
                    "queries_run": ["clinics alpha"],
                    "items": [
                        {"url": "https://Example.com/dir/?utm_source=x&b=2&a=1", "source_query": "clinics alpha", "tier_hint": "auto"},
                        {"url": "https://example.com/dir?a=1&b=2"},
                        {"url": "https://example.com/other", "tier_hint": "browser"},
                        {"url": "https://other.org/api/items", "tier_hint": "http"},
                    ],
                },
            },
        },
        {
            "jsonrpc": "2.0",
            "id": 5,
            "method": "tools/call",
            "params": {"name": "queue_claim", "arguments": {"worker_id": "wb_strict", "tier": "browser_only", "wave_id": 1}},
        },
        {
            "jsonrpc": "2.0",
            "id": 6,
            "method": "tools/call",
            "params": {"name": "queue_release", "arguments": {"task_id": 3, "status": "done", "wave_id": 1, "discovered_api": "https://example.com/api.json"}},
        },
        {
            "jsonrpc": "2.0",
            "id": 7,
            "method": "tools/call",
            "params": {"name": "queue_claim", "arguments": {"worker_id": "wh1", "tier": "http", "wave_id": 1}},
        },
        {
            "jsonrpc": "2.0",
            "id": 8,
            "method": "tools/call",
            "params": {"name": "queue_claim", "arguments": {"worker_id": "wh2", "tier": "http", "wave_id": 1}},
        },
        {
            "jsonrpc": "2.0",
            "id": 80,
            "method": "tools/call",
            "params": {"name": "queue_claim", "arguments": {"worker_id": "wh_empty", "tier": "http", "wave_id": 1}},
        },
        {
            "jsonrpc": "2.0",
            "id": 9,
            "method": "tools/call",
            "params": {
                "name": "results_submit",
                "arguments": {
                    "task_id": 1,
                    "wave_id": 1,
                    "worker_id": "wh1",
                    "records": [
                        {
                            "id": "rec-1",
                            "domain": "example.com",
                            "source_url": "https://example.com/dir?a=1&b=2",
                            "extracted_at": "2026-12-18T12:00:00Z",
                            "raw_evidence": "Clinic Alpha - Phone 555-0100",
                            "data": {"name": "Clinic Alpha", "phone": None},
                        },
                        {
                            "id": "rec-bad",
                            "domain": "example.com",
                            "source_url": "https://example.com/bad",
                            "extracted_at": "not-a-timestamp",
                            "raw_evidence": "bad",
                            "data": {},
                        },
                    ],
                },
            },
        },
        {
            "jsonrpc": "2.0",
            "id": 10,
            "method": "tools/call",
            "params": {"name": "queue_release", "arguments": {"task_id": 1, "status": "needs_browser", "wave_id": 1}},
        },
        {
            "jsonrpc": "2.0",
            "id": 11,
            "method": "tools/call",
            "params": {"name": "queue_update_tier", "arguments": {"domain": "example.com", "tier_hint": "http", "discovered_api": "https://example.com/api.json"}},
        },
        {
            "jsonrpc": "2.0",
            "id": 12,
            "method": "tools/call",
            "params": {"name": "queue_release", "arguments": {"task_id": 4, "status": "done", "wave_id": 1}},
        },
        {
            "jsonrpc": "2.0",
            "id": 13,
            "method": "tools/call",
            "params": {"name": "wave_finish", "arguments": {"wave_id": 1}},
        },
        {
            "jsonrpc": "2.0",
            "id": 14,
            "method": "tools/call",
            "params": {"name": "queue_status", "arguments": {}},
        },
        {
            "jsonrpc": "2.0",
            "id": 15,
            "method": "tools/call",
            "params": {"name": "results_page", "arguments": {"offset": 0, "limit": 10, "include_raw_evidence": False}},
        },
        {
            "jsonrpc": "2.0",
            "id": 16,
            "method": "tools/call",
            "params": {"name": "export_report", "arguments": {"format": "jsonl", "output_path": "out.jsonl"}},
        },
        {
            "jsonrpc": "2.0",
            "id": 17,
            "method": "tools/call",
            "params": {"name": "export_report", "arguments": {"format": "csv", "output_path": "out.csv"}},
        },
        {
            "jsonrpc": "2.0",
            "id": 18,
            "method": "tools/call",
            "params": {"name": "export_report", "arguments": {"format": "metrics", "output_path": "metrics.json"}},
        },
        {
            "jsonrpc": "2.0",
            "id": 19,
            "method": "tools/call",
            "params": {"name": "export_report", "arguments": {"format": "markdown", "output_path": "report.md"}},
        },
        {
            "jsonrpc": "2.0",
            "id": 20,
            "method": "tools/call",
            "params": {"name": "queue_enqueue", "arguments": {"url": "https://example.com/missing-items"}},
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
    expected_tools = {
        "wave_start",
        "wave_finish",
        "queue_enqueue",
        "queue_update_tier",
        "queue_claim",
        "results_submit",
        "queue_release",
        "record_fetch_status",
        "queue_status",
        "results_page",
        "export_report",
    }
    assert tool_names == expected_tools, tool_names
    enq = json.loads(responses[4]["content"][0]["text"])
    assert enq["enqueued"] == 3 and enq["duplicates"] == 1, enq
    c_strict = json.loads(responses[5]["content"][0]["text"])
    assert c_strict["claimed"] is True and c_strict["task"]["task_id"] == 3, c_strict
    c1 = json.loads(responses[7]["content"][0]["text"])
    c2 = json.loads(responses[8]["content"][0]["text"])
    c_empty = json.loads(responses[80]["content"][0]["text"])
    assert c1["claimed"] is True and c1["task"]["task_id"] == 1, c1
    assert c2["claimed"] is True and c2["task"]["task_id"] == 4, c2  # different domain claimed
    assert c_empty["claimed"] is False, c_empty
    sub = json.loads(responses[9]["content"][0]["text"])
    assert sub["accepted"] == 1 and len(sub["rejected"]) == 1 and sub["total_valid"] == 1, sub
    upd = json.loads(responses[11]["content"][0]["text"])
    assert upd["updated"] == 1, upd
    wf = json.loads(responses[13]["content"][0]["text"])
    assert wf["new_results"] == 1 and wf["yield_pct"] == 100.0, wf
    st = json.loads(responses[14]["content"][0]["text"])
    assert st["queue"]["done"] == 2 and st["queue"]["pending"] == 1, st
    assert st["pending_by_tier"]["http"] == 1 and st["distinct_pending_domains"] == 1, st
    assert st["waves"]["completed"] == 1 and st["recent_queries"] == ["clinics alpha"], st
    page = json.loads(responses[15]["content"][0]["text"])
    assert page["returned"] == 1 and "raw_evidence" not in page["records"][0], page
    with (tmp_path / "out.csv").open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == 1 and rows[0]["data.name"] == "Clinic Alpha", rows
    assert responses[20]["isError"] is True, responses[20]
    assert "items" in responses[20]["content"][0]["text"], responses[20]
    metrics = json.loads((tmp_path / "metrics.json").read_text(encoding="utf-8"))
    assert metrics["efficiency"]["needs_browser_count"] == 1 and metrics["efficiency"]["schema_rejections"] == 1, metrics["efficiency"]
    assert metrics["efficiency"]["empty_claims"] == 1, metrics["efficiency"]
    assert metrics["data_completeness"]["name"]["fill_rate_pct"] == 100.0, metrics["data_completeness"]
    assert metrics["data_completeness"]["phone"]["fill_rate_pct"] == 0.0, metrics["data_completeness"]
    assert (tmp_path / "out.jsonl").exists() and (tmp_path / "report.md").exists()

    # Verify HTML-to-Markdown helper CLI (JSON-LD, relative link resolution, chrome stripping, SPA hint)
    sample_html = (
        '<html><head><script type="application/ld+json">{"@type":"Organization","name":"Clinic Alpha"}</script></head>'
        '<body><nav><a href="/nav">Skip</a></nav><main><h1>Dir</h1><p><a href="/p/1">Item 1</a></p>'
        '<table><tr><th>A</th><th>B</th></tr><tr><td>1</td><td>2</td></tr></table></main></body></html>'
    )
    md_proc = subprocess.run(
        [sys.executable, str(root / "scripts" / "html_to_md.py"), "--engine", "stdlib", "--base-url", "https://example.com/dir/", "--json-ld"],
        input=sample_html,
        text=True,
        capture_output=True,
        check=True,
    )
    assert "## Embedded JSON-LD" in md_proc.stdout and '"Clinic Alpha"' in md_proc.stdout, md_proc.stdout
    assert "[Item 1](https://example.com/p/1)" in md_proc.stdout, md_proc.stdout
    assert "| A | B |" in md_proc.stdout and "Skip" not in md_proc.stdout, md_proc.stdout

    spa_proc = subprocess.run(
        [sys.executable, str(root / "scripts" / "html_to_md.py"), "--engine", "stdlib"],
        input='<html><body><div id="__next"></div><script src="/app.js"></script></body></html>',
        text=True,
        capture_output=True,
        check=True,
    )
    assert "empty_js_shell" in spa_proc.stderr, spa_proc.stderr

    # Verify external command resolution prioritizes PATH binaries and optional uvx/npx runners cleanly
    import importlib.util
    spec = importlib.util.spec_from_file_location("html_to_md", root / "scripts" / "html_to_md.py")
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    orig_which = mod.shutil.which
    try:
        mod.shutil.which = lambda name: f"/usr/bin/{name}" if name in {"uvx", "npx"} else None
        assert mod._build_external_command("trafilatura", allow_runners=False) is None
        cmd_uvx, use_tmp = mod._build_external_command("trafilatura", allow_runners=True)
        assert cmd_uvx[0] == "/usr/bin/uvx" and "trafilatura" in cmd_uvx and use_tmp is False
        cmd_npx, use_tmp_def = mod._build_external_command("defuddle", allow_runners=True)
        assert cmd_npx[0] == "/usr/bin/npx" and "defuddle" in cmd_npx and use_tmp_def is True
    finally:
        mod.shutil.which = orig_which

    # Verify queue_release(status='requeue'), max_per_domain concurrency, and RSS/Atom feed_xml parsing
    rss_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<rss version="2.0"><channel><title>Sample Feed</title>'
        '<item><title>Item One</title><link>/item/1</link><pubDate>2026-12-19</pubDate>'
        '<description><![CDATA[Example <b>item</b>]]></description></item></channel></rss>'
    )
    rss_proc = subprocess.run(
        [sys.executable, str(root / "scripts" / "html_to_md.py"), "--base-url", "https://example.com"],
        input=rss_xml,
        text=True,
        capture_output=True,
        check=True,
    )
    assert "# Sample Feed" in rss_proc.stdout and "[Item One](https://example.com/item/1)" in rss_proc.stdout, rss_proc.stdout

    requeue_reqs = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "queue_enqueue", "arguments": {"items": [{"url": "https://example.org/p/1", "tier_hint": "http"}, {"url": "https://example.org/p/2", "tier_hint": "http"}]}}},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "queue_claim", "arguments": {"worker_id": "w1", "tier": "http", "max_per_domain": 2}}},
        {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "queue_claim", "arguments": {"worker_id": "w2", "tier": "http", "max_per_domain": 2}}},
        {"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "queue_release", "arguments": {"task_id": 1, "status": "requeue", "reason": "early_exit"}}},
        {"jsonrpc": "2.0", "id": 6, "method": "tools/call", "params": {"name": "queue_status", "arguments": {}}},
    ]
    rq_proc = subprocess.run(
        [sys.executable, str(root / "scripts" / "harvester_mcp.py"), "--root", str(tmp_path), "--db", str(tmp_path / "rq.db"), "--schema", str(schema_path)],
        input="\n".join(json.dumps(r) for r in requeue_reqs) + "\n",
        text=True,
        capture_output=True,
        check=True,
    )
    rq_resp = {r["id"]: r["result"] for r in (json.loads(line) for line in rq_proc.stdout.splitlines() if line.strip())}
    assert json.loads(rq_resp[3]["content"][0]["text"])["claimed"] is True
    assert json.loads(rq_resp[4]["content"][0]["text"])["claimed"] is True
    rq_st = json.loads(rq_resp[6]["content"][0]["text"])
    assert rq_st["queue"]["pending"] == 1 and rq_st["queue"]["running"] == 1, rq_st

    # Verify configurable wave/browser/lease caps and reported HTTP circuit breaker (302 != block)
    caps_reqs = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "wave_start", "arguments": {"phase": "harvest", "workers_dispatched": 1}}},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "wave_start", "arguments": {"phase": "harvest", "workers_dispatched": 1}}},
        {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "queue_enqueue", "arguments": {"items": [
            {"url": "https://a.example.org/1", "tier_hint": "auto"},
            {"url": "https://b.example.org/1", "tier_hint": "browser"},
            {"url": "https://c.example.org/1", "tier_hint": "http"},
            {"url": "https://c.example.org/2", "tier_hint": "http"},
        ]}}},
        {"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "queue_claim", "arguments": {"worker_id": "wb1", "tier": "browser"}}},
        {"jsonrpc": "2.0", "id": 6, "method": "tools/call", "params": {"name": "queue_claim", "arguments": {"worker_id": "wb2", "tier": "browser_only"}}},
        {"jsonrpc": "2.0", "id": 7, "method": "tools/call", "params": {"name": "queue_claim", "arguments": {"worker_id": "wh1", "tier": "http"}}},
        {"jsonrpc": "2.0", "id": 8, "method": "tools/call", "params": {"name": "record_fetch_status", "arguments": {"domain": "c.example.org", "http_status": 302}}},
        {"jsonrpc": "2.0", "id": 9, "method": "tools/call", "params": {"name": "record_fetch_status", "arguments": {"domain": "c.example.org", "http_status": 429}}},
        {"jsonrpc": "2.0", "id": 10, "method": "tools/call", "params": {"name": "record_fetch_status", "arguments": {"domain": "c.example.org", "http_status": 302}}},
        {"jsonrpc": "2.0", "id": 11, "method": "tools/call", "params": {"name": "record_fetch_status", "arguments": {"domain": "c.example.org", "http_status": 200}}},
        {"jsonrpc": "2.0", "id": 12, "method": "tools/call", "params": {"name": "record_fetch_status", "arguments": {"domain": "c.example.org", "http_status": 403}}},
        {"jsonrpc": "2.0", "id": 13, "method": "tools/call", "params": {"name": "record_fetch_status", "arguments": {"domain": "c.example.org", "http_status": 403}}},
        {"jsonrpc": "2.0", "id": 14, "method": "tools/call", "params": {"name": "queue_status", "arguments": {}}},
    ]
    caps_proc = subprocess.run(
        [
            sys.executable,
            str(root / "scripts" / "harvester_mcp.py"),
            "--root", str(tmp_path),
            "--db", str(tmp_path / "caps.db"),
            "--schema", str(schema_path),
            "--max-waves", "1",
            "--max-concurrent-browsers", "1",
            "--max-active-leases", "2",
            "--block-after-http-errors", "2",
        ],
        input="\n".join(json.dumps(r) for r in caps_reqs) + "\n",
        text=True,
        capture_output=True,
        check=True,
    )
    cr = {r["id"]: r["result"] for r in (json.loads(line) for line in caps_proc.stdout.splitlines() if line.strip())}
    assert cr[3]["isError"] is True and "max_waves cap reached" in cr[3]["content"][0]["text"], cr[3]
    assert json.loads(cr[5]["content"][0]["text"])["claimed"] is True
    c6 = json.loads(cr[6]["content"][0]["text"])
    assert c6["claimed"] is False and c6["reason"] == "max_concurrent_browsers_reached", c6
    assert json.loads(cr[7]["content"][0]["text"])["claimed"] is True
    s8 = json.loads(cr[8]["content"][0]["text"])
    assert s8["redirect_not_blocked"] is True and s8["domain_blocked"] is False and s8["consecutive_errors"] == 0, s8
    s9 = json.loads(cr[9]["content"][0]["text"])
    assert s9["consecutive_errors"] == 1 and s9["domain_blocked"] is False, s9
    s10 = json.loads(cr[10]["content"][0]["text"])
    assert s10["redirect_not_blocked"] is True and s10["consecutive_errors"] == 1 and s10["domain_blocked"] is False, s10
    s11 = json.loads(cr[11]["content"][0]["text"])
    assert s11["consecutive_errors"] == 0 and s11["domain_blocked"] is False, s11
    s12 = json.loads(cr[12]["content"][0]["text"])
    assert s12["consecutive_errors"] == 1 and s12["domain_blocked"] is False, s12
    s13 = json.loads(cr[13]["content"][0]["text"])
    assert s13["consecutive_errors"] == 2 and s13["domain_blocked"] is True, s13
    cst = json.loads(cr[14]["content"][0]["text"])
    assert cst["limits"] == {
        "max_waves": 1,
        "max_concurrent_browsers": 1,
        "max_active_leases": 2,
        "block_after_http_errors": 2,
    }, cst
    assert any(b["domain"] == "c.example.org" for b in cst["blocked_domains"]), cst

    # Verify max_active_leases and queue_release(http_status=401) with strict threshold=1
    strict_reqs = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "queue_enqueue", "arguments": {"items": [
            {"url": "https://s.example.org/1", "tier_hint": "http"},
            {"url": "https://s.example.org/2", "tier_hint": "http"},
            {"url": "https://t.example.org/1", "tier_hint": "http"},
        ]}}},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "queue_claim", "arguments": {"worker_id": "w1", "tier": "http"}}},
        {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "queue_claim", "arguments": {"worker_id": "w2", "tier": "http"}}},
        {"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "queue_release", "arguments": {"task_id": 1, "status": "done", "http_status": 401, "reason": "unauthorized"}}},
        {"jsonrpc": "2.0", "id": 6, "method": "tools/call", "params": {"name": "queue_status", "arguments": {}}},
    ]
    strict_proc = subprocess.run(
        [
            sys.executable,
            str(root / "scripts" / "harvester_mcp.py"),
            "--root", str(tmp_path),
            "--db", str(tmp_path / "strict.db"),
            "--schema", str(schema_path),
            "--max-active-leases", "1",
            "--block-after-http-errors", "1",
        ],
        input="\n".join(json.dumps(r) for r in strict_reqs) + "\n",
        text=True,
        capture_output=True,
        check=True,
    )
    sr = {r["id"]: r["result"] for r in (json.loads(line) for line in strict_proc.stdout.splitlines() if line.strip())}
    assert json.loads(sr[3]["content"][0]["text"])["claimed"] is True
    s4 = json.loads(sr[4]["content"][0]["text"])
    assert s4["claimed"] is False and s4["reason"] == "max_active_leases_reached", s4
    s5 = json.loads(sr[5]["content"][0]["text"])
    assert s5["domain_blocked"] is True and s5["http_state"]["consecutive_errors"] == 1, s5
    sst = json.loads(sr[6]["content"][0]["text"])
    assert sst["queue"]["blocked"] == 1 and any(b["domain"] == "s.example.org" for b in sst["blocked_domains"]), sst
PY
elif command -v jq >/dev/null 2>&1; then
  jq empty "schemas/output.schema.json"
elif command -v node >/dev/null 2>&1; then
  node -e 'JSON.parse(require("fs").readFileSync("schemas/output.schema.json", "utf8"))'
else
  echo "⚠️  No JSON validator (python3/jq/node) found; skipping JSON syntax check."
fi

echo "✅ All harvester smoke checks passed."
