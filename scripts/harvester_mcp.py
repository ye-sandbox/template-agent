#!/usr/bin/env python3
"""Zero-dependency MCP stdio server for Harvester queue and result coordination.

Coordinates Scouters and Harvesters over SQLite (WAL mode) with atomic domain-locked
leases, URL canonicalization/deduplication, schema validation, and report export.
"""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse


TRACKING_QUERY_PARAMS = frozenset(
    {
        "utm_source",
        "utm_medium",
        "utm_campaign",
        "utm_term",
        "utm_content",
        "fbclid",
        "gclid",
        "mc_cid",
        "mc_eid",
    }
)


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def canonicalize_url(raw_url: str) -> tuple[str, str]:
    """Normalize an HTTP(S) URL and extract its lowercase domain."""
    parsed = urlparse(raw_url.strip())
    scheme = parsed.scheme.lower()
    if scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError(f"Invalid HTTP(S) URL: {raw_url!r}")

    host = parsed.hostname.lower()
    port = parsed.port
    if (scheme == "http" and port == 80) or (scheme == "https" and port == 443):
        port = None
    netloc = f"{host}:{port}" if port else host

    path = parsed.path or "/"
    if path != "/" and path.endswith("/"):
        path = path.rstrip("/")

    filtered_query = [
        (k, v)
        for k, v in parse_qsl(parsed.query, keep_blank_values=True)
        if k.lower() not in TRACKING_QUERY_PARAMS
    ]
    filtered_query.sort()
    query = urlencode(filtered_query)

    canonical = urlunparse((scheme, netloc, path, "", query, ""))
    return canonical, host


class HarvesterStore:
    """SQLite-backed atomic queue, domain lock, and grounded results store."""

    def __init__(self, root_dir: Path, db_path: Path, schema_path: Path) -> None:
        self.root_dir = root_dir.resolve()
        self.db_path = db_path.resolve()
        self.schema_path = schema_path.resolve()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(
            str(self.db_path),
            timeout=30.0,
            isolation_level=None,
            check_same_thread=False,
        )
        self.conn.row_factory = sqlite3.Row
        self._init_db()

    def _init_db(self) -> None:
        self.conn.execute("PRAGMA journal_mode=WAL;")
        self.conn.execute("PRAGMA busy_timeout=10000;")
        self.conn.execute("PRAGMA foreign_keys=ON;")
        self.conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS queue_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                canonical_url TEXT NOT NULL UNIQUE,
                url TEXT NOT NULL,
                domain TEXT NOT NULL,
                source_query TEXT,
                priority INTEGER NOT NULL DEFAULT 0,
                tier_hint TEXT NOT NULL DEFAULT 'auto',
                status TEXT NOT NULL DEFAULT 'pending',
                worker_id TEXT,
                lease_token TEXT,
                lease_expires_at REAL,
                attempts INTEGER NOT NULL DEFAULT 0,
                reason TEXT,
                metadata_json TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_queue_status_priority
                ON queue_items (status, priority DESC, id ASC);

            CREATE INDEX IF NOT EXISTS idx_queue_domain_status
                ON queue_items (domain, status);

            CREATE TABLE IF NOT EXISTS blocked_domains (
                domain TEXT PRIMARY KEY,
                reason TEXT NOT NULL,
                blocked_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS results (
                id TEXT PRIMARY KEY,
                task_id INTEGER REFERENCES queue_items(id),
                domain TEXT NOT NULL,
                source_url TEXT NOT NULL,
                extracted_at TEXT NOT NULL,
                raw_evidence TEXT NOT NULL,
                data_json TEXT NOT NULL,
                record_json TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            """
        )

    def _reclaim_expired_leases(self, now_ts: float, now_iso: str) -> int:
        cur = self.conn.execute(
            """
            UPDATE queue_items
               SET status = 'pending',
                   worker_id = NULL,
                   lease_token = NULL,
                   lease_expires_at = NULL,
                   reason = 'lease_expired',
                   updated_at = ?
             WHERE status = 'running'
               AND lease_expires_at IS NOT NULL
               AND lease_expires_at < ?
            """,
            (now_iso, now_ts),
        )
        return cur.rowcount

    def enqueue(self, items: list[dict[str, Any]]) -> dict[str, Any]:
        now_iso = utc_now_iso()
        enqueued = 0
        duplicates = 0
        blocked_skipped = 0
        invalid: list[dict[str, Any]] = []

        self.conn.execute("BEGIN IMMEDIATE;")
        try:
            for idx, item in enumerate(items):
                if not isinstance(item, dict) or not isinstance(item.get("url"), str):
                    invalid.append({"index": idx, "error": "Missing string field 'url'"})
                    continue
                try:
                    canonical, domain = canonicalize_url(item["url"])
                except ValueError as exc:
                    invalid.append({"index": idx, "error": str(exc)})
                    continue

                blocked = self.conn.execute(
                    "SELECT 1 FROM blocked_domains WHERE domain = ?", (domain,)
                ).fetchone()
                if blocked:
                    blocked_skipped += 1
                    continue

                tier_hint = str(item.get("tier_hint") or "auto")
                if tier_hint not in {"auto", "http", "browser"}:
                    tier_hint = "auto"

                priority = int(item.get("priority", 0))
                source_query = item.get("source_query")
                metadata = item.get("metadata")
                metadata_json = json.dumps(metadata, ensure_ascii=False) if metadata is not None else None

                cur = self.conn.execute(
                    """
                    INSERT OR IGNORE INTO queue_items (
                        canonical_url, url, domain, source_query, priority, tier_hint,
                        status, metadata_json, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, 'pending', ?, ?, ?)
                    """,
                    (
                        canonical,
                        item["url"].strip(),
                        domain,
                        str(source_query) if source_query is not None else None,
                        priority,
                        tier_hint,
                        metadata_json,
                        now_iso,
                        now_iso,
                    ),
                )
                if cur.rowcount == 1:
                    enqueued += 1
                else:
                    duplicates += 1

            total_pending = self.conn.execute(
                "SELECT COUNT(*) FROM queue_items WHERE status = 'pending'"
            ).fetchone()[0]
            self.conn.execute("COMMIT;")
        except Exception:
            self.conn.execute("ROLLBACK;")
            raise

        return {
            "enqueued": enqueued,
            "duplicates": duplicates,
            "blocked_skipped": blocked_skipped,
            "invalid": invalid,
            "total_pending": total_pending,
        }

    def claim(
        self,
        worker_id: str,
        tier: str = "any",
        lease_seconds: int = 300,
        respect_domain_lock: bool = True,
    ) -> dict[str, Any]:
        if tier not in {"any", "http", "browser"}:
            raise ValueError("tier must be one of: any, http, browser")
        if lease_seconds <= 0:
            raise ValueError("lease_seconds must be > 0")

        now_ts = time.time()
        now_iso = utc_now_iso()
        lease_expires_at = now_ts + lease_seconds
        lease_token = uuid.uuid4().hex

        tier_clause = ""
        if tier == "http":
            tier_clause = "AND q.tier_hint IN ('auto', 'http')"
        elif tier == "browser":
            tier_clause = "AND q.tier_hint IN ('auto', 'browser')"

        domain_lock_clause = ""
        if respect_domain_lock:
            domain_lock_clause = """
                AND q.domain NOT IN (
                    SELECT DISTINCT domain FROM queue_items WHERE status = 'running'
                )
            """

        self.conn.execute("BEGIN IMMEDIATE;")
        try:
            reclaimed = self._reclaim_expired_leases(now_ts, now_iso)
            row = self.conn.execute(
                f"""
                SELECT q.*
                  FROM queue_items q
                 WHERE q.status = 'pending'
                   AND q.domain NOT IN (SELECT domain FROM blocked_domains)
                   {tier_clause}
                   {domain_lock_clause}
                 ORDER BY q.priority DESC, q.id ASC
                 LIMIT 1
                """
            ).fetchone()

            if row is None:
                self.conn.execute("COMMIT;")
                return {
                    "claimed": False,
                    "reclaimed_expired": reclaimed,
                    "reason": "no_eligible_items",
                }

            self.conn.execute(
                """
                UPDATE queue_items
                   SET status = 'running',
                       worker_id = ?,
                       lease_token = ?,
                       lease_expires_at = ?,
                       attempts = attempts + 1,
                       updated_at = ?
                 WHERE id = ?
                """,
                (worker_id, lease_token, lease_expires_at, now_iso, row["id"]),
            )
            attempts = row["attempts"] + 1
            self.conn.execute("COMMIT;")
        except Exception:
            self.conn.execute("ROLLBACK;")
            raise

        metadata = json.loads(row["metadata_json"]) if row["metadata_json"] else None
        return {
            "claimed": True,
            "reclaimed_expired": reclaimed,
            "task": {
                "task_id": row["id"],
                "lease_token": lease_token,
                "url": row["url"],
                "canonical_url": row["canonical_url"],
                "domain": row["domain"],
                "tier_hint": row["tier_hint"],
                "source_query": row["source_query"],
                "attempts": attempts,
                "metadata": metadata,
            },
        }

    def _load_schema(self) -> dict[str, Any]:
        if not self.schema_path.exists():
            return {
                "required": ["id", "domain", "source_url", "extracted_at", "raw_evidence", "data"],
                "additionalProperties": False,
            }
        return json.loads(self.schema_path.read_text(encoding="utf-8"))

    def _validate_record(self, record: Any, schema: dict[str, Any]) -> str | None:
        if not isinstance(record, dict):
            return "Record must be a JSON object"

        required = schema.get(
            "required", ["id", "domain", "source_url", "extracted_at", "raw_evidence", "data"]
        )
        for key in required:
            if key not in record:
                return f"Missing required field '{key}'"

        if schema.get("additionalProperties") is False and isinstance(schema.get("properties"), dict):
            allowed = set(schema["properties"].keys())
            extra = sorted(set(record.keys()) - allowed)
            if extra:
                return f"Unexpected fields not allowed by schema: {', '.join(extra)}"

        for text_key in ("id", "domain", "raw_evidence", "extracted_at"):
            val = record.get(text_key)
            if not isinstance(val, str) or not val.strip():
                return f"Field '{text_key}' must be a non-empty string"

        source_url = record.get("source_url")
        if not isinstance(source_url, str) or not source_url.strip():
            return "Field 'source_url' must be a non-empty URL string"
        try:
            canonicalize_url(source_url)
        except ValueError as exc:
            return str(exc)

        if not isinstance(record.get("data"), dict):
            return "Field 'data' must be a JSON object"

        return None

    def submit_results(
        self, records: list[dict[str, Any]], task_id: int | None = None
    ) -> dict[str, Any]:
        schema = self._load_schema()
        now_iso = utc_now_iso()
        accepted = 0
        duplicates = 0
        rejected: list[dict[str, Any]] = []

        self.conn.execute("BEGIN IMMEDIATE;")
        try:
            for idx, record in enumerate(records):
                err = self._validate_record(record, schema)
                if err is not None:
                    rejected.append({"index": idx, "error": err})
                    continue

                cur = self.conn.execute(
                    """
                    INSERT OR IGNORE INTO results (
                        id, task_id, domain, source_url, extracted_at,
                        raw_evidence, data_json, record_json, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        record["id"],
                        task_id,
                        record["domain"],
                        record["source_url"],
                        record["extracted_at"],
                        record["raw_evidence"],
                        json.dumps(record["data"], ensure_ascii=False),
                        json.dumps(record, ensure_ascii=False),
                        now_iso,
                    ),
                )
                if cur.rowcount == 1:
                    accepted += 1
                else:
                    duplicates += 1

            total_valid = self.conn.execute("SELECT COUNT(*) FROM results").fetchone()[0]
            self.conn.execute("COMMIT;")
        except Exception:
            self.conn.execute("ROLLBACK;")
            raise

        return {
            "accepted": accepted,
            "duplicates": duplicates,
            "rejected": rejected,
            "total_valid": total_valid,
        }

    def release(
        self,
        task_id: int,
        status: str,
        lease_token: str | None = None,
        reason: str | None = None,
    ) -> dict[str, Any]:
        valid_statuses = {"done", "partial", "needs_browser", "blocked", "stalled", "error"}
        if status not in valid_statuses:
            raise ValueError(f"Invalid release status: {status!r}")

        now_iso = utc_now_iso()
        domain_blocked = False

        self.conn.execute("BEGIN IMMEDIATE;")
        try:
            row = self.conn.execute(
                "SELECT id, domain, status, lease_token FROM queue_items WHERE id = ?",
                (task_id,),
            ).fetchone()
            if row is None:
                raise ValueError(f"Unknown task_id: {task_id}")
            if lease_token and row["lease_token"] and row["lease_token"] != lease_token:
                raise ValueError("lease_token mismatch for task_id")

            if status == "needs_browser":
                self.conn.execute(
                    """
                    UPDATE queue_items
                       SET status = 'pending',
                           tier_hint = 'browser',
                           worker_id = NULL,
                           lease_token = NULL,
                           lease_expires_at = NULL,
                           reason = ?,
                           updated_at = ?
                     WHERE id = ?
                    """,
                    (reason or "needs_browser", now_iso, task_id),
                )
            elif status == "blocked":
                self.conn.execute(
                    """
                    INSERT OR IGNORE INTO blocked_domains (domain, reason, blocked_at)
                    VALUES (?, ?, ?)
                    """,
                    (row["domain"], reason or "blocked", now_iso),
                )
                self.conn.execute(
                    """
                    UPDATE queue_items
                       SET status = 'blocked',
                           worker_id = NULL,
                           lease_token = NULL,
                           lease_expires_at = NULL,
                           reason = ?,
                           updated_at = ?
                     WHERE id = ? OR (domain = ? AND status = 'pending')
                    """,
                    (reason or "blocked", now_iso, task_id, row["domain"]),
                )
                domain_blocked = True
            else:
                self.conn.execute(
                    """
                    UPDATE queue_items
                       SET status = ?,
                           worker_id = NULL,
                           lease_token = NULL,
                           lease_expires_at = NULL,
                           reason = ?,
                           updated_at = ?
                     WHERE id = ?
                    """,
                    (status, reason, now_iso, task_id),
                )
            self.conn.execute("COMMIT;")
        except Exception:
            self.conn.execute("ROLLBACK;")
            raise

        return {
            "released": True,
            "task_id": task_id,
            "status": status,
            "domain": row["domain"],
            "domain_blocked": domain_blocked,
        }

    def status(self) -> dict[str, Any]:
        now_ts = time.time()
        now_iso = utc_now_iso()
        self.conn.execute("BEGIN IMMEDIATE;")
        try:
            reclaimed = self._reclaim_expired_leases(now_ts, now_iso)
            counts_rows = self.conn.execute(
                "SELECT status, COUNT(*) AS cnt FROM queue_items GROUP BY status"
            ).fetchall()
            counts = {
                "pending": 0,
                "running": 0,
                "done": 0,
                "partial": 0,
                "blocked": 0,
                "stalled": 0,
                "error": 0,
            }
            for r in counts_rows:
                counts[r["status"]] = r["cnt"]

            blocked_domains = [
                {"domain": r["domain"], "reason": r["reason"]}
                for r in self.conn.execute(
                    "SELECT domain, reason FROM blocked_domains ORDER BY domain"
                ).fetchall()
            ]
            unique_results = self.conn.execute("SELECT COUNT(*) FROM results").fetchone()[0]
            domains_with_results = [
                {"domain": r["domain"], "records": r["cnt"]}
                for r in self.conn.execute(
                    "SELECT domain, COUNT(*) AS cnt FROM results GROUP BY domain ORDER BY cnt DESC"
                ).fetchall()
            ]
            self.conn.execute("COMMIT;")
        except Exception:
            self.conn.execute("ROLLBACK;")
            raise

        recommended_phase = (
            "scout" if counts["pending"] == 0 and counts["running"] == 0 else "harvest"
        )
        return {
            "queue": counts,
            "reclaimed_expired": reclaimed,
            "blocked_domains": blocked_domains,
            "unique_results": unique_results,
            "domains_with_results": domains_with_results,
            "recommended_phase": recommended_phase,
        }

    def _safe_output_path(self, raw_path: str) -> Path:
        candidate = (self.root_dir / raw_path).resolve()
        if candidate != self.root_dir and self.root_dir not in candidate.parents:
            raise ValueError(f"Output path escapes workspace root: {raw_path!r}")
        candidate.parent.mkdir(parents=True, exist_ok=True)
        return candidate

    def export_report(
        self, fmt: str = "jsonl", output_path: str | None = None
    ) -> dict[str, Any]:
        if fmt not in {"jsonl", "json", "markdown"}:
            raise ValueError("format must be one of: jsonl, json, markdown")

        default_rel = {
            "jsonl": "data/results.jsonl",
            "json": "data/results.json",
            "markdown": "data/report.md",
        }[fmt]
        dest = self._safe_output_path(output_path or default_rel)

        rows = self.conn.execute(
            "SELECT record_json FROM results ORDER BY created_at ASC, id ASC"
        ).fetchall()
        records = [json.loads(r["record_json"]) for r in rows]
        summary = self.status()

        if fmt == "jsonl":
            content = "\n".join(json.dumps(rec, ensure_ascii=False) for rec in records)
            if content:
                content += "\n"
        elif fmt == "json":
            content = json.dumps({"summary": summary, "records": records}, indent=2, ensure_ascii=False) + "\n"
        else:
            lines = [
                "# Harvester Campaign Report",
                "",
                f"- **Unique valid records:** {summary['unique_results']}",
                f"- **Queue counts:** `{json.dumps(summary['queue'])}`",
                f"- **Blocked domains:** {len(summary['blocked_domains'])}",
                "",
                "## Records by Domain",
                "",
                "| Domain | Records |",
                "|---|---|",
            ]
            for item in summary["domains_with_results"]:
                lines.append(f"| `{item['domain']}` | {item['records']} |")
            if summary["blocked_domains"]:
                lines.extend(["", "## Blocked Domains", ""])
                for b in summary["blocked_domains"]:
                    lines.append(f"- `{b['domain']}` — {b['reason']}")
            content = "\n".join(lines) + "\n"

        dest.write_text(content, encoding="utf-8")
        return {
            "exported_records": len(records),
            "output_path": str(dest.relative_to(self.root_dir)),
            "summary": summary,
        }


TOOLS_SCHEMA: list[dict[str, Any]] = [
    {
        "name": "queue_enqueue",
        "description": "Normalize, deduplicate, and enqueue candidate URLs discovered by Scouters or Harvesters.",
        "inputSchema": {
            "type": "object",
            "required": ["items"],
            "properties": {
                "items": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "required": ["url"],
                        "properties": {
                            "url": {"type": "string"},
                            "source_query": {"type": "string"},
                            "priority": {"type": "integer", "default": 0},
                            "tier_hint": {
                                "type": "string",
                                "enum": ["auto", "http", "browser"],
                                "default": "auto",
                            },
                            "metadata": {"type": "object"},
                        },
                    },
                }
            },
        },
    },
    {
        "name": "queue_claim",
        "description": "Atomically claim one pending URL while enforcing per-domain concurrency locks and lease TTL.",
        "inputSchema": {
            "type": "object",
            "required": ["worker_id"],
            "properties": {
                "worker_id": {"type": "string"},
                "tier": {
                    "type": "string",
                    "enum": ["any", "http", "browser"],
                    "default": "any",
                },
                "lease_seconds": {"type": "integer", "default": 300},
                "respect_domain_lock": {"type": "boolean", "default": True},
            },
        },
    },
    {
        "name": "results_submit",
        "description": "Validate extracted records against schemas/output.schema.json and store unique items.",
        "inputSchema": {
            "type": "object",
            "required": ["records"],
            "properties": {
                "task_id": {"type": "integer"},
                "records": {"type": "array", "items": {"type": "object"}},
            },
        },
    },
    {
        "name": "queue_release",
        "description": "Release a claimed task lease and record final status (done, partial, needs_browser, blocked, stalled, error).",
        "inputSchema": {
            "type": "object",
            "required": ["task_id", "status"],
            "properties": {
                "task_id": {"type": "integer"},
                "status": {
                    "type": "string",
                    "enum": ["done", "partial", "needs_browser", "blocked", "stalled", "error"],
                },
                "lease_token": {"type": "string"},
                "reason": {"type": "string"},
            },
        },
    },
    {
        "name": "queue_status",
        "description": "Inspect compact queue counts, blocked domains, extracted record coverage, and recommended phase (scout vs harvest).",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "export_report",
        "description": "Export validated results and summary metrics to jsonl, json, or markdown inside the workspace.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "format": {
                    "type": "string",
                    "enum": ["jsonl", "json", "markdown"],
                    "default": "jsonl",
                },
                "output_path": {"type": "string"},
            },
        },
    },
]


def call_tool(store: HarvesterStore, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    if name == "queue_enqueue":
        return store.enqueue(arguments.get("items", []))
    if name == "queue_claim":
        return store.claim(
            worker_id=str(arguments["worker_id"]),
            tier=str(arguments.get("tier", "any")),
            lease_seconds=int(arguments.get("lease_seconds", 300)),
            respect_domain_lock=bool(arguments.get("respect_domain_lock", True)),
        )
    if name == "results_submit":
        task_id = arguments.get("task_id")
        return store.submit_results(
            records=arguments.get("records", []),
            task_id=int(task_id) if task_id is not None else None,
        )
    if name == "queue_release":
        return store.release(
            task_id=int(arguments["task_id"]),
            status=str(arguments["status"]),
            lease_token=arguments.get("lease_token"),
            reason=arguments.get("reason"),
        )
    if name == "queue_status":
        return store.status()
    if name == "export_report":
        return store.export_report(
            fmt=str(arguments.get("format", "jsonl")),
            output_path=arguments.get("output_path"),
        )
    raise ValueError(f"Unknown tool: {name}")


def read_message() -> tuple[dict[str, Any] | None, str]:
    """Read one JSON-RPC message supporting both newline-delimited and Content-Length framing."""
    while True:
        line = sys.stdin.buffer.readline()
        if not line:
            return None, "jsonl"
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith(b"{"):
            return json.loads(stripped.decode("utf-8")), "jsonl"

        headers: dict[str, str] = {}
        cur_line = stripped.decode("ascii", errors="replace")
        while cur_line:
            if ":" in cur_line:
                k, v = cur_line.split(":", 1)
                headers[k.strip().lower()] = v.strip()
            next_line = sys.stdin.buffer.readline()
            if not next_line:
                return None, "lsp"
            cur_line = next_line.strip().decode("ascii", errors="replace")

        length = int(headers.get("content-length", "0"))
        if length <= 0:
            continue
        payload = sys.stdin.buffer.read(length)
        if not payload:
            return None, "lsp"
        return json.loads(payload.decode("utf-8")), "lsp"


def write_message(payload: dict[str, Any], framing: str) -> None:
    encoded = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    if framing == "lsp":
        header = f"Content-Length: {len(encoded)}\r\n\r\n".encode("ascii")
        sys.stdout.buffer.write(header + encoded)
    else:
        sys.stdout.buffer.write(encoded + b"\n")
    sys.stdout.buffer.flush()


def serve_stdio(store: HarvesterStore) -> None:
    while True:
        msg, framing = read_message()
        if msg is None:
            break
        msg_id = msg.get("id")
        method = msg.get("method", "")
        params = msg.get("params") or {}

        # Notifications have no id and expect no reply.
        if msg_id is None:
            continue

        try:
            if method == "initialize":
                proto = params.get("protocolVersion") or "2024-11-05"
                result: dict[str, Any] = {
                    "protocolVersion": proto,
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "harvester-queue", "version": "1.0.0"},
                }
            elif method == "ping":
                result = {}
            elif method == "tools/list":
                result = {"tools": TOOLS_SCHEMA}
            elif method == "tools/call":
                tool_name = params.get("name", "")
                tool_args = params.get("arguments") or {}
                try:
                    tool_out = call_tool(store, tool_name, tool_args)
                    is_err = bool(
                        tool_name == "results_submit"
                        and tool_out.get("accepted", 0) == 0
                        and tool_out.get("duplicates", 0) == 0
                        and tool_out.get("rejected")
                    )
                    result = {
                        "content": [
                            {"type": "text", "text": json.dumps(tool_out, ensure_ascii=False)}
                        ],
                        "isError": is_err,
                    }
                except Exception as exc:
                    result = {
                        "content": [{"type": "text", "text": f"Tool error: {exc}"}],
                        "isError": True,
                    }
            else:
                write_message(
                    {
                        "jsonrpc": "2.0",
                        "id": msg_id,
                        "error": {"code": -32601, "message": f"Method not found: {method}"},
                    },
                    framing,
                )
                continue

            write_message({"jsonrpc": "2.0", "id": msg_id, "result": result}, framing)
        except Exception as exc:
            write_message(
                {
                    "jsonrpc": "2.0",
                    "id": msg_id,
                    "error": {"code": -32603, "message": str(exc)},
                },
                framing,
            )


def main() -> int:
    parser = argparse.ArgumentParser(description="Harvester MCP queue stdio server")
    parser.add_argument(
        "--root",
        default=os.environ.get("HARVESTER_ROOT", os.getcwd()),
        help="Workspace root directory (default: cwd)",
    )
    parser.add_argument(
        "--db",
        default=os.environ.get("HARVESTER_DB", "data/harvester.db"),
        help="SQLite queue database path relative to --root or absolute",
    )
    parser.add_argument(
        "--schema",
        default=os.environ.get("HARVESTER_SCHEMA", "schemas/output.schema.json"),
        help="JSON schema path relative to --root or absolute",
    )
    args = parser.parse_args()

    root_dir = Path(args.root).resolve()
    db_path = Path(args.db) if Path(args.db).is_absolute() else root_dir / args.db
    schema_path = (
        Path(args.schema) if Path(args.schema).is_absolute() else root_dir / args.schema
    )

    store = HarvesterStore(root_dir=root_dir, db_path=db_path, schema_path=schema_path)
    serve_stdio(store)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
