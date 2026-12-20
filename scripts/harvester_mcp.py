#!/usr/bin/env python3
"""Zero-dependency MCP stdio server for Harvester queue, metrics, and result coordination.

Coordinates Scouters, Harvesters, and Curators over SQLite (WAL mode) with atomic
domain-locked leases, URL canonicalization/deduplication, wave/attempt telemetry,
schema validation, and multi-format report export (JSONL, JSON, CSV, Markdown, Metrics).
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import math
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

CIRCUIT_BREAKER_HTTP_STATUSES = frozenset({401, 403, 429})


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _normalize_query_text(raw_query: str) -> str:
    return " ".join(raw_query.strip().lower().split())


def _is_valid_iso8601(value: str) -> bool:
    try:
        candidate = value.strip()
        if candidate.endswith("Z"):
            candidate = candidate[:-1] + "+00:00"
        datetime.fromisoformat(candidate)
        return True
    except ValueError:
        return False


def _percentile(sorted_vals: list[int], pct: float) -> float | None:
    if not sorted_vals:
        return None
    if len(sorted_vals) == 1:
        return float(sorted_vals[0])
    rank = (len(sorted_vals) - 1) * pct
    low = math.floor(rank)
    high = math.ceil(rank)
    if low == high:
        return float(sorted_vals[low])
    weight = rank - low
    return round(sorted_vals[low] * (1.0 - weight) + sorted_vals[high] * weight, 2)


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
    """SQLite-backed atomic queue, domain lock, wave/metrics tracker, and results store."""

    def __init__(
        self,
        root_dir: Path,
        db_path: Path,
        schema_path: Path,
        *,
        max_waves: int | None = None,
        max_concurrent_browsers: int | None = None,
        max_active_leases: int | None = None,
        block_after_consecutive_http_errors: int = 2,
    ) -> None:
        if max_waves is not None and max_waves <= 0:
            raise ValueError("max_waves must be >= 1")
        if max_concurrent_browsers is not None and max_concurrent_browsers <= 0:
            raise ValueError("max_concurrent_browsers must be >= 1")
        if max_active_leases is not None and max_active_leases <= 0:
            raise ValueError("max_active_leases must be >= 1")
        if block_after_consecutive_http_errors <= 0:
            raise ValueError("block_after_consecutive_http_errors must be >= 1")

        self.root_dir = root_dir.resolve()
        self.db_path = db_path.resolve()
        self.schema_path = schema_path.resolve()
        self.max_waves = max_waves
        self.max_concurrent_browsers = max_concurrent_browsers
        self.max_active_leases = max_active_leases
        self.block_after_consecutive_http_errors = block_after_consecutive_http_errors
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(
            str(self.db_path),
            timeout=30.0,
            isolation_level=None,
            check_same_thread=False,
        )
        self.conn.row_factory = sqlite3.Row
        self._init_db()

    def _ensure_column(self, table: str, column: str, definition: str) -> None:
        cols = {
            row["name"]
            for row in self.conn.execute(f"PRAGMA table_info({table});").fetchall()
        }
        if column not in cols:
            self.conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition};")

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
                claimed_at_ts REAL,
                discovered_api TEXT,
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

            CREATE TABLE IF NOT EXISTS domain_http_state (
                domain TEXT PRIMARY KEY,
                consecutive_errors INTEGER NOT NULL DEFAULT 0,
                last_status INTEGER,
                last_reason TEXT,
                updated_at TEXT NOT NULL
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

            CREATE TABLE IF NOT EXISTS waves (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                phase TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'running',
                workers_dispatched INTEGER NOT NULL DEFAULT 0,
                started_at TEXT NOT NULL,
                ended_at TEXT,
                started_results_count INTEGER NOT NULL DEFAULT 0,
                ended_results_count INTEGER,
                new_results INTEGER,
                yield_pct REAL,
                notes TEXT
            );

            CREATE TABLE IF NOT EXISTS scout_queries (
                query_norm TEXT PRIMARY KEY,
                raw_query TEXT NOT NULL,
                scouter_id TEXT,
                wave_id INTEGER REFERENCES waves(id),
                enqueued_count INTEGER NOT NULL DEFAULT 0,
                duplicate_count INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS task_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id INTEGER REFERENCES queue_items(id),
                wave_id INTEGER REFERENCES waves(id),
                worker_id TEXT NOT NULL,
                domain TEXT,
                tier_used TEXT NOT NULL,
                outcome TEXT NOT NULL,
                duration_ms INTEGER,
                records_submitted INTEGER NOT NULL DEFAULT 0,
                records_rejected INTEGER NOT NULL DEFAULT 0,
                discovered_api TEXT,
                reason TEXT,
                created_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_task_events_outcome
                ON task_events (outcome, tier_used);
            """
        )
        # Safe schema upgrades for pre-existing databases.
        self._ensure_column("queue_items", "claimed_at_ts", "REAL")
        self._ensure_column("queue_items", "discovered_api", "TEXT")
        self._ensure_column("queue_items", "claim_tier", "TEXT")

    def _reclaim_expired_leases(self, now_ts: float, now_iso: str) -> int:
        expired_rows = self.conn.execute(
            """
            SELECT id, worker_id, domain, tier_hint, claimed_at_ts
              FROM queue_items
             WHERE status = 'running'
               AND lease_expires_at IS NOT NULL
               AND lease_expires_at < ?
            """,
            (now_ts,),
        ).fetchall()
        if not expired_rows:
            return 0

        for row in expired_rows:
            duration_ms = (
                int((now_ts - row["claimed_at_ts"]) * 1000)
                if row["claimed_at_ts"] is not None
                else None
            )
            self.conn.execute(
                """
                INSERT INTO task_events (
                    task_id, worker_id, domain, tier_used, outcome,
                    duration_ms, reason, created_at
                ) VALUES (?, ?, ?, ?, 'lease_expired', ?, 'lease_expired', ?)
                """,
                (
                    row["id"],
                    row["worker_id"] or "unknown",
                    row["domain"],
                    row["tier_hint"],
                    duration_ms,
                    now_iso,
                ),
            )

        cur = self.conn.execute(
            """
            UPDATE queue_items
               SET status = 'pending',
                   worker_id = NULL,
                   claim_tier = NULL,
                   lease_token = NULL,
                   lease_expires_at = NULL,
                   claimed_at_ts = NULL,
                   reason = 'lease_expired',
                   updated_at = ?
             WHERE status = 'running'
               AND lease_expires_at IS NOT NULL
               AND lease_expires_at < ?
            """,
            (now_iso, now_ts),
        )
        return cur.rowcount

    def _validate_http_status(self, http_status: int) -> int:
        if isinstance(http_status, bool) or not isinstance(http_status, int):
            raise ValueError("http_status must be an integer between 100 and 599")
        if http_status < 100 or http_status > 599:
            raise ValueError(f"http_status out of range (100-599): {http_status}")
        return http_status

    def _record_http_status_unlocked(
        self,
        domain: str,
        http_status: int,
        reason: str | None,
        now_iso: str,
    ) -> dict[str, Any]:
        norm_domain = domain.strip().lower()
        if not norm_domain:
            raise ValueError("domain must be a non-empty string")
        code = self._validate_http_status(http_status)

        state_row = self.conn.execute(
            "SELECT consecutive_errors FROM domain_http_state WHERE domain = ?",
            (norm_domain,),
        ).fetchone()
        prev_errors = int(state_row["consecutive_errors"]) if state_row else 0
        domain_blocked = False
        redirect_not_blocked = 300 <= code < 400

        if code in CIRCUIT_BREAKER_HTTP_STATUSES:
            consecutive = prev_errors + 1
            if consecutive >= self.block_after_consecutive_http_errors:
                block_reason = reason or f"http_{code}_circuit_breaker ({consecutive}/{self.block_after_consecutive_http_errors})"
                self.conn.execute(
                    """
                    INSERT OR IGNORE INTO blocked_domains (domain, reason, blocked_at)
                    VALUES (?, ?, ?)
                    """,
                    (norm_domain, block_reason, now_iso),
                )
                self.conn.execute(
                    """
                    UPDATE queue_items
                       SET status = 'blocked',
                           worker_id = NULL,
                           claim_tier = NULL,
                           lease_token = NULL,
                           lease_expires_at = NULL,
                           claimed_at_ts = NULL,
                           reason = ?,
                           updated_at = ?
                     WHERE domain = ? AND status = 'pending'
                    """,
                    (block_reason, now_iso, norm_domain),
                )
                domain_blocked = True
        elif 200 <= code < 300:
            consecutive = 0
        else:
            # 3xx redirects (e.g., 302) and other non-breaker statuses neither block nor clear prior breaker hits.
            consecutive = prev_errors

        self.conn.execute(
            """
            INSERT INTO domain_http_state (domain, consecutive_errors, last_status, last_reason, updated_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(domain) DO UPDATE SET
                consecutive_errors = excluded.consecutive_errors,
                last_status = excluded.last_status,
                last_reason = COALESCE(excluded.last_reason, domain_http_state.last_reason),
                updated_at = excluded.updated_at
            """,
            (norm_domain, consecutive, code, reason, now_iso),
        )
        return {
            "domain": norm_domain,
            "http_status": code,
            "consecutive_errors": consecutive,
            "threshold": self.block_after_consecutive_http_errors,
            "domain_blocked": domain_blocked,
            "redirect_not_blocked": redirect_not_blocked,
        }

    def record_fetch_status(
        self,
        domain: str,
        http_status: int,
        reason: str | None = None,
    ) -> dict[str, Any]:
        """Record an executor-observed HTTP status for shared per-domain circuit breaking."""
        now_iso = utc_now_iso()
        self.conn.execute("BEGIN IMMEDIATE;")
        try:
            result = self._record_http_status_unlocked(domain, http_status, reason, now_iso)
            self.conn.execute("COMMIT;")
        except Exception:
            self.conn.execute("ROLLBACK;")
            raise
        return result

    def _record_scout_query(
        self,
        raw_query: str,
        scouter_id: str | None,
        wave_id: int | None,
        enqueued_delta: int,
        duplicate_delta: int,
        now_iso: str,
    ) -> None:
        norm = _normalize_query_text(raw_query)
        if not norm:
            return
        self.conn.execute(
            """
            INSERT INTO scout_queries (
                query_norm, raw_query, scouter_id, wave_id,
                enqueued_count, duplicate_count, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(query_norm) DO UPDATE SET
                enqueued_count = scout_queries.enqueued_count + excluded.enqueued_count,
                duplicate_count = scout_queries.duplicate_count + excluded.duplicate_count,
                scouter_id = COALESCE(excluded.scouter_id, scout_queries.scouter_id),
                wave_id = COALESCE(excluded.wave_id, scout_queries.wave_id),
                updated_at = excluded.updated_at
            """,
            (
                norm,
                raw_query.strip(),
                scouter_id,
                wave_id,
                enqueued_delta,
                duplicate_delta,
                now_iso,
                now_iso,
            ),
        )

    def wave_start(
        self,
        phase: str = "harvest",
        workers_dispatched: int = 0,
        notes: str | None = None,
    ) -> dict[str, Any]:
        if phase not in {"scout", "harvest", "curate"}:
            raise ValueError("phase must be one of: scout, harvest, curate")
        if workers_dispatched < 0:
            raise ValueError("workers_dispatched must be >= 0")

        now_iso = utc_now_iso()
        self.conn.execute("BEGIN IMMEDIATE;")
        try:
            existing_waves = self.conn.execute("SELECT COUNT(*) FROM waves").fetchone()[0]
            if self.max_waves is not None and existing_waves >= self.max_waves:
                raise ValueError(
                    f"max_waves cap reached ({existing_waves}/{self.max_waves}); "
                    "pass a higher --max-waves or use a separate --db for a new campaign."
                )
            started_results = self.conn.execute("SELECT COUNT(*) FROM results").fetchone()[0]
            cur = self.conn.execute(
                """
                INSERT INTO waves (
                    phase, status, workers_dispatched, started_at, started_results_count, notes
                ) VALUES (?, 'running', ?, ?, ?, ?)
                """,
                (phase, workers_dispatched, now_iso, started_results, notes),
            )
            wave_id = cur.lastrowid
            total_waves = existing_waves + 1
            self.conn.execute("COMMIT;")
        except Exception:
            self.conn.execute("ROLLBACK;")
            raise

        return {
            "wave_id": wave_id,
            "wave_number": total_waves,
            "phase": phase,
            "status": "running",
            "workers_dispatched": workers_dispatched,
            "started_results_count": started_results,
            "started_at": now_iso,
        }

    def wave_finish(self, wave_id: int, notes: str | None = None) -> dict[str, Any]:
        now_iso = utc_now_iso()
        self.conn.execute("BEGIN IMMEDIATE;")
        try:
            row = self.conn.execute("SELECT * FROM waves WHERE id = ?", (wave_id,)).fetchone()
            if row is None:
                raise ValueError(f"Unknown wave_id: {wave_id}")

            ended_results = self.conn.execute("SELECT COUNT(*) FROM results").fetchone()[0]
            started_results = int(row["started_results_count"] or 0)
            new_results = max(0, ended_results - started_results)
            if started_results > 0:
                yield_pct = round((new_results / started_results) * 100.0, 2)
            else:
                yield_pct = 100.0 if new_results > 0 else 0.0

            merged_notes = notes if notes is not None else row["notes"]
            self.conn.execute(
                """
                UPDATE waves
                   SET status = 'completed',
                       ended_at = ?,
                       ended_results_count = ?,
                       new_results = ?,
                       yield_pct = ?,
                       notes = ?
                 WHERE id = ?
                """,
                (now_iso, ended_results, new_results, yield_pct, merged_notes, wave_id),
            )
            self.conn.execute("COMMIT;")
        except Exception:
            self.conn.execute("ROLLBACK;")
            raise

        return {
            "wave_id": wave_id,
            "phase": row["phase"],
            "status": "completed",
            "started_results_count": started_results,
            "ended_results_count": ended_results,
            "new_results": new_results,
            "yield_pct": yield_pct,
            "ended_at": now_iso,
        }

    def enqueue(
        self,
        items: list[dict[str, Any]],
        scouter_id: str | None = None,
        queries_run: list[str] | None = None,
        wave_id: int | None = None,
    ) -> dict[str, Any]:
        now_iso = utc_now_iso()
        enqueued = 0
        duplicates = 0
        blocked_skipped = 0
        invalid: list[dict[str, Any]] = []
        per_query_counts: dict[str, tuple[int, int]] = {}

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
                    if isinstance(source_query, str) and source_query.strip():
                        enq_c, dup_c = per_query_counts.get(source_query, (0, 0))
                        per_query_counts[source_query] = (enq_c + 1, dup_c)
                else:
                    duplicates += 1
                    if isinstance(source_query, str) and source_query.strip():
                        enq_c, dup_c = per_query_counts.get(source_query, (0, 0))
                        per_query_counts[source_query] = (enq_c, dup_c + 1)

            for q_text, (enq_c, dup_c) in per_query_counts.items():
                self._record_scout_query(q_text, scouter_id, wave_id, enq_c, dup_c, now_iso)

            if queries_run:
                for q_text in queries_run:
                    if isinstance(q_text, str) and q_text not in per_query_counts:
                        self._record_scout_query(q_text, scouter_id, wave_id, 0, 0, now_iso)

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

    def update_tier(
        self,
        tier_hint: str,
        domain: str | None = None,
        task_id: int | None = None,
        discovered_api: str | None = None,
    ) -> dict[str, Any]:
        if tier_hint not in {"auto", "http", "browser"}:
            raise ValueError("tier_hint must be one of: auto, http, browser")
        if not domain and task_id is None:
            raise ValueError("Specify either 'domain' or 'task_id'")

        now_iso = utc_now_iso()
        self.conn.execute("BEGIN IMMEDIATE;")
        try:
            if task_id is not None:
                cur = self.conn.execute(
                    """
                    UPDATE queue_items
                       SET tier_hint = ?,
                           discovered_api = COALESCE(?, discovered_api),
                           updated_at = ?
                     WHERE id = ? AND status = 'pending'
                    """,
                    (tier_hint, discovered_api, now_iso, task_id),
                )
            else:
                norm_domain = domain.strip().lower() if domain else ""
                cur = self.conn.execute(
                    """
                    UPDATE queue_items
                       SET tier_hint = ?,
                           discovered_api = COALESCE(?, discovered_api),
                           updated_at = ?
                     WHERE domain = ? AND status = 'pending'
                    """,
                    (tier_hint, discovered_api, now_iso, norm_domain),
                )
            updated_count = cur.rowcount
            self.conn.execute("COMMIT;")
        except Exception:
            self.conn.execute("ROLLBACK;")
            raise

        return {
            "updated": updated_count,
            "tier_hint": tier_hint,
            "domain": domain.strip().lower() if domain else None,
            "task_id": task_id,
            "discovered_api": discovered_api,
        }

    def claim(
        self,
        worker_id: str,
        tier: str = "any",
        lease_seconds: int = 120,
        respect_domain_lock: bool = True,
        wave_id: int | None = None,
        max_per_domain: int = 1,
    ) -> dict[str, Any]:
        if tier not in {"any", "http", "browser", "browser_only"}:
            raise ValueError("tier must be one of: any, http, browser, browser_only")
        if lease_seconds <= 0:
            raise ValueError("lease_seconds must be > 0")
        if max_per_domain <= 0:
            raise ValueError("max_per_domain must be > 0")

        now_ts = time.time()
        now_iso = utc_now_iso()
        lease_expires_at = now_ts + lease_seconds
        lease_token = uuid.uuid4().hex

        tier_clause = ""
        if tier == "http":
            tier_clause = "AND q.tier_hint IN ('auto', 'http')"
        elif tier == "browser":
            tier_clause = "AND q.tier_hint IN ('auto', 'browser')"
        elif tier == "browser_only":
            tier_clause = "AND q.tier_hint = 'browser'"

        # Browser workers MUST never share concurrent tabs on the same domain.
        effective_max_per_domain = 1 if tier in {"browser", "browser_only"} else max_per_domain
        domain_lock_clause = ""
        params: list[Any] = []
        if respect_domain_lock:
            domain_lock_clause = """
                AND (
                    SELECT COUNT(*)
                      FROM queue_items q2
                     WHERE q2.domain = q.domain
                       AND q2.status = 'running'
                ) < ?
            """
            params.append(effective_max_per_domain)

        event_tier = "browser" if tier == "browser_only" else tier

        self.conn.execute("BEGIN IMMEDIATE;")
        try:
            reclaimed = self._reclaim_expired_leases(now_ts, now_iso)
            if self.max_active_leases is not None:
                active_leases = self.conn.execute(
                    "SELECT COUNT(*) FROM queue_items WHERE status = 'running'"
                ).fetchone()[0]
                if active_leases >= self.max_active_leases:
                    self.conn.execute(
                        """
                        INSERT INTO task_events (
                            task_id, wave_id, worker_id, domain, tier_used, outcome, reason, created_at
                        ) VALUES (NULL, ?, ?, NULL, ?, 'empty_claim', 'max_active_leases_reached', ?)
                        """,
                        (wave_id, worker_id, event_tier, now_iso),
                    )
                    self.conn.execute("COMMIT;")
                    return {
                        "claimed": False,
                        "reclaimed_expired": reclaimed,
                        "reason": "max_active_leases_reached",
                        "active_leases": active_leases,
                        "max_active_leases": self.max_active_leases,
                    }

            if tier in {"browser", "browser_only"} and self.max_concurrent_browsers is not None:
                active_browsers = self.conn.execute(
                    """
                    SELECT COUNT(*)
                      FROM queue_items
                     WHERE status = 'running'
                       AND (claim_tier = 'browser' OR tier_hint = 'browser')
                    """
                ).fetchone()[0]
                if active_browsers >= self.max_concurrent_browsers:
                    self.conn.execute(
                        """
                        INSERT INTO task_events (
                            task_id, wave_id, worker_id, domain, tier_used, outcome, reason, created_at
                        ) VALUES (NULL, ?, ?, NULL, ?, 'empty_claim', 'max_concurrent_browsers_reached', ?)
                        """,
                        (wave_id, worker_id, event_tier, now_iso),
                    )
                    self.conn.execute("COMMIT;")
                    return {
                        "claimed": False,
                        "reclaimed_expired": reclaimed,
                        "reason": "max_concurrent_browsers_reached",
                        "active_browsers": active_browsers,
                        "max_concurrent_browsers": self.max_concurrent_browsers,
                    }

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
                """,
                params,
            ).fetchone()

            if row is None:
                self.conn.execute(
                    """
                    INSERT INTO task_events (
                        task_id, wave_id, worker_id, domain, tier_used, outcome, reason, created_at
                    ) VALUES (NULL, ?, ?, NULL, ?, 'empty_claim', 'no_eligible_items', ?)
                    """,
                    (wave_id, worker_id, event_tier, now_iso),
                )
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
                       claim_tier = ?,
                       lease_token = ?,
                       lease_expires_at = ?,
                       claimed_at_ts = ?,
                       attempts = attempts + 1,
                       updated_at = ?
                 WHERE id = ?
                """,
                (worker_id, event_tier, lease_token, lease_expires_at, now_ts, now_iso, row["id"]),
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
                "discovered_api": row["discovered_api"],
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

        if not _is_valid_iso8601(record["extracted_at"]):
            return "Field 'extracted_at' must be a valid ISO-8601 timestamp"

        source_url = record.get("source_url")
        if not isinstance(source_url, str) or not source_url.strip():
            return "Field 'source_url' must be a non-empty URL string"
        try:
            canonicalize_url(source_url)
        except ValueError as exc:
            return str(exc)

        data_obj = record.get("data")
        if not isinstance(data_obj, dict):
            return "Field 'data' must be a JSON object"

        # Lightweight validation if project customized data.required / data.additionalProperties.
        data_schema = (schema.get("properties") or {}).get("data")
        if isinstance(data_schema, dict):
            for req_key in data_schema.get("required") or []:
                if req_key not in data_obj:
                    return f"Missing required field 'data.{req_key}'"
            if data_schema.get("additionalProperties") is False and isinstance(
                data_schema.get("properties"), dict
            ):
                allowed_data = set(data_schema["properties"].keys())
                extra_data = sorted(set(data_obj.keys()) - allowed_data)
                if extra_data:
                    return f"Unexpected fields in 'data': {', '.join(extra_data)}"

        return None

    def submit_results(
        self,
        records: list[dict[str, Any]],
        task_id: int | None = None,
        wave_id: int | None = None,
        worker_id: str | None = None,
    ) -> dict[str, Any]:
        schema = self._load_schema()
        now_iso = utc_now_iso()
        accepted = 0
        duplicates = 0
        rejected: list[dict[str, Any]] = []

        self.conn.execute("BEGIN IMMEDIATE;")
        try:
            task_row = None
            if task_id is not None:
                task_row = self.conn.execute(
                    "SELECT worker_id, domain, tier_hint FROM queue_items WHERE id = ?",
                    (task_id,),
                ).fetchone()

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

            self.conn.execute(
                """
                INSERT INTO task_events (
                    task_id, wave_id, worker_id, domain, tier_used, outcome,
                    records_submitted, records_rejected, reason, created_at
                ) VALUES (?, ?, ?, ?, ?, 'submit', ?, ?, NULL, ?)
                """,
                (
                    task_id,
                    wave_id,
                    worker_id or (task_row["worker_id"] if task_row else None) or "unknown",
                    task_row["domain"] if task_row else None,
                    task_row["tier_hint"] if task_row else "any",
                    accepted + duplicates,
                    len(rejected),
                    now_iso,
                ),
            )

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
        wave_id: int | None = None,
        discovered_api: str | None = None,
        tier_used: str | None = None,
        http_status: int | None = None,
    ) -> dict[str, Any]:
        valid_statuses = {"done", "partial", "needs_browser", "requeue", "blocked", "stalled", "error"}
        if status not in valid_statuses:
            raise ValueError(f"Invalid release status: {status!r}")
        if http_status is not None:
            self._validate_http_status(http_status)

        now_ts = time.time()
        now_iso = utc_now_iso()
        domain_blocked = False
        http_state: dict[str, Any] | None = None

        self.conn.execute("BEGIN IMMEDIATE;")
        try:
            row = self.conn.execute(
                """
                SELECT id, domain, status, worker_id, tier_hint, lease_token, claimed_at_ts
                  FROM queue_items
                 WHERE id = ?
                """,
                (task_id,),
            ).fetchone()
            if row is None:
                raise ValueError(f"Unknown task_id: {task_id}")
            if lease_token and row["lease_token"] and row["lease_token"] != lease_token:
                raise ValueError("lease_token mismatch for task_id")

            duration_ms = (
                int((now_ts - row["claimed_at_ts"]) * 1000)
                if row["claimed_at_ts"] is not None
                else None
            )
            resolved_tier = tier_used or (
                "http" if status == "needs_browser" else row["tier_hint"]
            )
            self.conn.execute(
                """
                INSERT INTO task_events (
                    task_id, wave_id, worker_id, domain, tier_used, outcome,
                    duration_ms, discovered_api, reason, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    task_id,
                    wave_id,
                    row["worker_id"] or "unknown",
                    row["domain"],
                    resolved_tier,
                    status,
                    duration_ms,
                    discovered_api,
                    reason,
                    now_iso,
                ),
            )

            if status == "requeue":
                self.conn.execute(
                    """
                    UPDATE queue_items
                       SET status = 'pending',
                           worker_id = NULL,
                           claim_tier = NULL,
                           lease_token = NULL,
                           lease_expires_at = NULL,
                           claimed_at_ts = NULL,
                           reason = ?,
                           updated_at = ?
                     WHERE id = ?
                    """,
                    (reason or "requeued", now_iso, task_id),
                )
            elif status == "needs_browser":
                self.conn.execute(
                    """
                    UPDATE queue_items
                       SET status = 'pending',
                           tier_hint = 'browser',
                           worker_id = NULL,
                           claim_tier = NULL,
                           lease_token = NULL,
                           lease_expires_at = NULL,
                           claimed_at_ts = NULL,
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
                           claim_tier = NULL,
                           lease_token = NULL,
                           lease_expires_at = NULL,
                           claimed_at_ts = NULL,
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
                           claim_tier = NULL,
                           lease_token = NULL,
                           lease_expires_at = NULL,
                           claimed_at_ts = NULL,
                           discovered_api = COALESCE(?, discovered_api),
                           reason = ?,
                           updated_at = ?
                     WHERE id = ?
                    """,
                    (status, discovered_api, reason, now_iso, task_id),
                )
            if http_status is not None:
                http_state = self._record_http_status_unlocked(
                    row["domain"], http_status, reason, now_iso
                )
                if http_state["domain_blocked"]:
                    domain_blocked = True
            self.conn.execute("COMMIT;")
        except Exception:
            self.conn.execute("ROLLBACK;")
            raise

        result: dict[str, Any] = {
            "released": True,
            "task_id": task_id,
            "status": status,
            "domain": row["domain"],
            "domain_blocked": domain_blocked,
            "duration_ms": duration_ms,
        }
        if http_state is not None:
            result["http_state"] = http_state
        return result

    def _compute_metrics_unlocked(self) -> dict[str, Any]:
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

        pending_by_tier = {"auto": 0, "http": 0, "browser": 0}
        for r in self.conn.execute(
            """
            SELECT tier_hint, COUNT(*) AS cnt
              FROM queue_items
             WHERE status = 'pending'
               AND domain NOT IN (SELECT domain FROM blocked_domains)
             GROUP BY tier_hint
            """
        ).fetchall():
            pending_by_tier[r["tier_hint"]] = r["cnt"]

        distinct_pending_domains = self.conn.execute(
            """
            SELECT COUNT(DISTINCT domain)
              FROM queue_items
             WHERE status = 'pending'
               AND domain NOT IN (SELECT domain FROM blocked_domains)
            """
        ).fetchone()[0]

        claimable_domains = self.conn.execute(
            """
            SELECT COUNT(DISTINCT domain)
              FROM queue_items
             WHERE status = 'pending'
               AND domain NOT IN (SELECT domain FROM blocked_domains)
               AND domain NOT IN (SELECT DISTINCT domain FROM queue_items WHERE status = 'running')
            """
        ).fetchone()[0]

        blocked_domains = [
            {"domain": r["domain"], "reason": r["reason"], "blocked_at": r["blocked_at"]}
            for r in self.conn.execute(
                "SELECT domain, reason, blocked_at FROM blocked_domains ORDER BY domain"
            ).fetchall()
        ]
        unique_results = self.conn.execute("SELECT COUNT(*) FROM results").fetchone()[0]
        domains_with_results = [
            {"domain": r["domain"], "records": r["cnt"]}
            for r in self.conn.execute(
                "SELECT domain, COUNT(*) AS cnt FROM results GROUP BY domain ORDER BY cnt DESC"
            ).fetchall()
        ]

        wave_rows = [
            dict(r)
            for r in self.conn.execute("SELECT * FROM waves ORDER BY id ASC").fetchall()
        ]

        event_rows = self.conn.execute("SELECT * FROM task_events ORDER BY id ASC").fetchall()
        outcomes_by_tier: dict[str, dict[str, int]] = {}
        durations_by_tier: dict[str, list[int]] = {}
        release_outcomes = {
            "done",
            "partial",
            "needs_browser",
            "blocked",
            "stalled",
            "error",
            "lease_expired",
        }
        total_releases = 0
        needs_browser_count = 0
        empty_claims = 0
        total_claims_attempted = 0
        total_submitted = 0
        total_rejected = 0

        for ev in event_rows:
            tier_key = ev["tier_used"] or "any"
            outcome = ev["outcome"]
            if outcome == "submit":
                total_submitted += int(ev["records_submitted"] or 0)
                total_rejected += int(ev["records_rejected"] or 0)
                continue

            tier_bucket = outcomes_by_tier.setdefault(tier_key, {})
            tier_bucket[outcome] = tier_bucket.get(outcome, 0) + 1

            if outcome == "empty_claim":
                empty_claims += 1
                total_claims_attempted += 1
            elif outcome in release_outcomes:
                total_releases += 1
                total_claims_attempted += 1
                if outcome == "needs_browser":
                    needs_browser_count += 1
                if ev["duration_ms"] is not None:
                    durations_by_tier.setdefault(tier_key, []).append(int(ev["duration_ms"]))

        latency_ms_by_tier: dict[str, dict[str, Any]] = {}
        for tier_key, vals in durations_by_tier.items():
            sorted_vals = sorted(vals)
            latency_ms_by_tier[tier_key] = {
                "count": len(sorted_vals),
                "min": sorted_vals[0],
                "avg": round(sum(sorted_vals) / len(sorted_vals), 2),
                "p50": _percentile(sorted_vals, 0.50),
                "p95": _percentile(sorted_vals, 0.95),
                "max": sorted_vals[-1],
            }

        discovered_api_domains = [
            {"domain": r["domain"], "discovered_api": r["discovered_api"]}
            for r in self.conn.execute(
                """
                SELECT DISTINCT domain, discovered_api
                  FROM queue_items
                 WHERE discovered_api IS NOT NULL
                 ORDER BY domain
                """
            ).fetchall()
        ]

        scout_queries = [
            dict(r)
            for r in self.conn.execute(
                "SELECT raw_query, scouter_id, wave_id, enqueued_count, duplicate_count, updated_at FROM scout_queries ORDER BY updated_at DESC"
            ).fetchall()
        ]

        # Field completeness across data.* in results.
        data_rows = self.conn.execute("SELECT data_json FROM results").fetchall()
        field_non_null: dict[str, int] = {}
        all_data_keys: set[str] = set()
        for r in data_rows:
            d_obj = json.loads(r["data_json"])
            if isinstance(d_obj, dict):
                all_data_keys.update(d_obj.keys())
                for k, v in d_obj.items():
                    if v is not None and (not isinstance(v, str) or v.strip() != ""):
                        field_non_null[k] = field_non_null.get(k, 0) + 1

        data_completeness: dict[str, dict[str, Any]] = {}
        if unique_results > 0:
            for k in sorted(all_data_keys):
                nn = field_non_null.get(k, 0)
                data_completeness[k] = {
                    "non_null": nn,
                    "missing_or_null": unique_results - nn,
                    "fill_rate_pct": round((nn / unique_results) * 100.0, 2),
                }

        efficiency = {
            "total_releases": total_releases,
            "empty_claims": empty_claims,
            "empty_claim_rate_pct": (
                round((empty_claims / total_claims_attempted) * 100.0, 2)
                if total_claims_attempted > 0
                else 0.0
            ),
            "needs_browser_count": needs_browser_count,
            "needs_browser_rate_pct": (
                round((needs_browser_count / total_releases) * 100.0, 2)
                if total_releases > 0
                else 0.0
            ),
            "records_submitted": total_submitted,
            "schema_rejections": total_rejected,
            "schema_rejection_rate_pct": (
                round((total_rejected / (total_submitted + total_rejected)) * 100.0, 2)
                if (total_submitted + total_rejected) > 0
                else 0.0
            ),
            "discovered_api_domains_count": len(discovered_api_domains),
            "scout_queries_total": len(scout_queries),
        }

        return {
            "queue": counts,
            "pending_by_tier": pending_by_tier,
            "distinct_pending_domains": distinct_pending_domains,
            "claimable_domains": claimable_domains,
            "blocked_domains": blocked_domains,
            "unique_results": unique_results,
            "domains_with_results": domains_with_results,
            "waves": wave_rows,
            "scout_queries": scout_queries,
            "outcomes_by_tier": outcomes_by_tier,
            "latency_ms_by_tier": latency_ms_by_tier,
            "discovered_api_domains": discovered_api_domains,
            "data_completeness": data_completeness,
            "efficiency": efficiency,
        }

    def status(self) -> dict[str, Any]:
        now_ts = time.time()
        now_iso = utc_now_iso()
        self.conn.execute("BEGIN IMMEDIATE;")
        try:
            reclaimed = self._reclaim_expired_leases(now_ts, now_iso)
            full = self._compute_metrics_unlocked()
            self.conn.execute("COMMIT;")
        except Exception:
            self.conn.execute("ROLLBACK;")
            raise

        counts = full["queue"]
        recommended_phase = (
            "scout" if counts["pending"] == 0 and counts["running"] == 0 else "harvest"
        )
        completed_waves = [w for w in full["waves"] if w["status"] == "completed"]
        running_waves = [w for w in full["waves"] if w["status"] == "running"]
        return {
            "queue": counts,
            "pending_by_tier": full["pending_by_tier"],
            "distinct_pending_domains": full["distinct_pending_domains"],
            "claimable_domains": full["claimable_domains"],
            "reclaimed_expired": reclaimed,
            "blocked_domains": [{"domain": b["domain"], "reason": b["reason"]} for b in full["blocked_domains"]],
            "unique_results": full["unique_results"],
            "domains_with_results": full["domains_with_results"],
            "waves": {
                "total": len(full["waves"]),
                "completed": len(completed_waves),
                "running": len(running_waves),
                "recent": full["waves"][-5:],
            },
            "scout_queries_count": len(full["scout_queries"]),
            "recent_queries": [q["raw_query"] for q in full["scout_queries"][:20]],
            "metrics_summary": {
                "efficiency": full["efficiency"],
                "latency_ms_by_tier": full["latency_ms_by_tier"],
                "discovered_api_domains": full["discovered_api_domains"],
            },
            "limits": {
                "max_waves": self.max_waves,
                "max_concurrent_browsers": self.max_concurrent_browsers,
                "max_active_leases": self.max_active_leases,
                "block_after_http_errors": self.block_after_consecutive_http_errors,
            },
            "recommended_phase": recommended_phase,
        }

    def results_page(
        self,
        offset: int = 0,
        limit: int = 50,
        domain: str | None = None,
        include_raw_evidence: bool = False,
    ) -> dict[str, Any]:
        if offset < 0:
            raise ValueError("offset must be >= 0")
        if limit <= 0 or limit > 500:
            raise ValueError("limit must be between 1 and 500")

        where_clause = ""
        params: list[Any] = []
        if domain:
            where_clause = "WHERE domain = ?"
            params.append(domain.strip().lower())

        total = self.conn.execute(
            f"SELECT COUNT(*) FROM results {where_clause}", params
        ).fetchone()[0]
        rows = self.conn.execute(
            f"""
            SELECT record_json
              FROM results
              {where_clause}
             ORDER BY created_at ASC, id ASC
             LIMIT ? OFFSET ?
            """,
            [*params, limit, offset],
        ).fetchall()

        records: list[dict[str, Any]] = []
        for r in rows:
            rec = json.loads(r["record_json"])
            if not include_raw_evidence:
                rec = {k: v for k, v in rec.items() if k != "raw_evidence"}
            records.append(rec)

        return {
            "total": total,
            "offset": offset,
            "limit": limit,
            "returned": len(records),
            "has_more": (offset + len(records)) < total,
            "records": records,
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
        if fmt not in {"jsonl", "json", "csv", "markdown", "metrics"}:
            raise ValueError("format must be one of: jsonl, json, csv, markdown, metrics")

        default_rel = {
            "jsonl": "data/results.jsonl",
            "json": "data/results.json",
            "csv": "data/results.csv",
            "markdown": "data/report.md",
            "metrics": "data/metrics.json",
        }[fmt]
        dest = self._safe_output_path(output_path or default_rel)

        rows = self.conn.execute(
            "SELECT record_json FROM results ORDER BY created_at ASC, id ASC"
        ).fetchall()
        records = [json.loads(r["record_json"]) for r in rows]

        now_ts = time.time()
        now_iso = utc_now_iso()
        self.conn.execute("BEGIN IMMEDIATE;")
        try:
            self._reclaim_expired_leases(now_ts, now_iso)
            full_metrics = self._compute_metrics_unlocked()
            self.conn.execute("COMMIT;")
        except Exception:
            self.conn.execute("ROLLBACK;")
            raise

        summary = {
            "queue": full_metrics["queue"],
            "pending_by_tier": full_metrics["pending_by_tier"],
            "distinct_pending_domains": full_metrics["distinct_pending_domains"],
            "blocked_domains": full_metrics["blocked_domains"],
            "unique_results": full_metrics["unique_results"],
            "domains_with_results": full_metrics["domains_with_results"],
            "efficiency": full_metrics["efficiency"],
        }

        if fmt == "jsonl":
            content = "\n".join(json.dumps(rec, ensure_ascii=False) for rec in records)
            if content:
                content += "\n"
        elif fmt == "json":
            content = json.dumps({"summary": summary, "records": records}, indent=2, ensure_ascii=False) + "\n"
        elif fmt == "metrics":
            payload = {"generated_at": now_iso, **full_metrics}
            content = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
        elif fmt == "csv":
            data_keys = sorted(
                {
                    k
                    for rec in records
                    if isinstance(rec.get("data"), dict)
                    for k in rec["data"].keys()
                }
            )
            fieldnames = [
                "id",
                "domain",
                "source_url",
                "extracted_at",
                "raw_evidence",
                *[f"data.{k}" for k in data_keys],
            ]
            buf = io.StringIO()
            writer = csv.DictWriter(buf, fieldnames=fieldnames)
            writer.writeheader()
            for rec in records:
                row_dict: dict[str, Any] = {
                    "id": rec.get("id", ""),
                    "domain": rec.get("domain", ""),
                    "source_url": rec.get("source_url", ""),
                    "extracted_at": rec.get("extracted_at", ""),
                    "raw_evidence": rec.get("raw_evidence", ""),
                }
                d_obj = rec.get("data") or {}
                for k in data_keys:
                    val = d_obj.get(k)
                    if isinstance(val, (dict, list)):
                        row_dict[f"data.{k}"] = json.dumps(val, ensure_ascii=False)
                    elif val is None:
                        row_dict[f"data.{k}"] = ""
                    else:
                        row_dict[f"data.{k}"] = val
                writer.writerow(row_dict)
            content = buf.getvalue()
        else:
            eff = full_metrics["efficiency"]
            lines = [
                "# Harvester Campaign Operational Report",
                "",
                f"- **Generated at:** `{now_iso}`",
                f"- **Unique valid records:** {full_metrics['unique_results']}",
                f"- **Queue counts:** `{json.dumps(full_metrics['queue'])}`",
                f"- **Pending by tier:** `{json.dumps(full_metrics['pending_by_tier'])}`",
                f"- **Blocked domains:** {len(full_metrics['blocked_domains'])}",
                f"- **Needs-browser escalation rate:** {eff['needs_browser_rate_pct']}% ({eff['needs_browser_count']}/{eff['total_releases']})",
                f"- **Empty claim waste rate:** {eff['empty_claim_rate_pct']}% ({eff['empty_claims']} empty claims)",
                f"- **Schema rejection rate:** {eff['schema_rejection_rate_pct']}% ({eff['schema_rejections']} rejected)",
                "",
                "## Waves History",
                "",
                "| Wave | Phase | Status | Workers | New Results | Yield % |",
                "|---|---|---|---:|---:|---:|",
            ]
            for w in full_metrics["waves"]:
                lines.append(
                    f"| {w['id']} | `{w['phase']}` | `{w['status']}` | {w['workers_dispatched']} | "
                    f"{w['new_results'] if w['new_results'] is not None else '-'} | "
                    f"{w['yield_pct'] if w['yield_pct'] is not None else '-'} |"
                )

            lines.extend(
                [
                    "",
                    "## Tier Outcomes & Latency",
                    "",
                    "| Tier | Outcomes | Latency avg / p50 / p95 (ms) |",
                    "|---|---|---|",
                ]
            )
            all_tiers = sorted(
                set(full_metrics["outcomes_by_tier"].keys())
                | set(full_metrics["latency_ms_by_tier"].keys())
            )
            for t in all_tiers:
                out_str = json.dumps(full_metrics["outcomes_by_tier"].get(t, {}))
                lat = full_metrics["latency_ms_by_tier"].get(t)
                lat_str = f"{lat['avg']} / {lat['p50']} / {lat['p95']}" if lat else "-"
                lines.append(f"| `{t}` | `{out_str}` | {lat_str} |")

            if full_metrics["data_completeness"]:
                lines.extend(
                    [
                        "",
                        "## Data Field Completeness (`data.*`)",
                        "",
                        "| Field | Non-null | Missing/Null | Fill Rate % |",
                        "|---|---:|---:|---:|",
                    ]
                )
                for field, stats in full_metrics["data_completeness"].items():
                    lines.append(
                        f"| `{field}` | {stats['non_null']} | {stats['missing_or_null']} | {stats['fill_rate_pct']}% |"
                    )

            lines.extend(
                [
                    "",
                    "## Records by Domain",
                    "",
                    "| Domain | Records |",
                    "|---|---:|",
                ]
            )
            for item in full_metrics["domains_with_results"]:
                lines.append(f"| `{item['domain']}` | {item['records']} |")

            if full_metrics["discovered_api_domains"]:
                lines.extend(["", "## Discovered XHR/JSON APIs", ""])
                for api_item in full_metrics["discovered_api_domains"]:
                    lines.append(f"- `{api_item['domain']}` -> `{api_item['discovered_api']}`")

            if full_metrics["blocked_domains"]:
                lines.extend(["", "## Blocked Domains", ""])
                for b in full_metrics["blocked_domains"]:
                    lines.append(f"- `{b['domain']}` — {b['reason']}")
            content = "\n".join(lines) + "\n"

        dest.write_text(content, encoding="utf-8")
        return {
            "exported_records": len(records),
            "format": fmt,
            "output_path": str(dest.relative_to(self.root_dir)),
            "summary": summary,
        }


TOOLS_SCHEMA: list[dict[str, Any]] = [
    {
        "name": "wave_start",
        "description": "Start and persist a tracked Orchestrator wave (scout, harvest, or curate) for max_waves and yield metrics.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "phase": {"type": "string", "enum": ["scout", "harvest", "curate"], "default": "harvest"},
                "workers_dispatched": {"type": "integer", "default": 0},
                "notes": {"type": "string"},
            },
        },
    },
    {
        "name": "wave_finish",
        "description": "Finalize a tracked wave and compute new unique records and yield_pct.",
        "inputSchema": {
            "type": "object",
            "required": ["wave_id"],
            "properties": {
                "wave_id": {"type": "integer"},
                "notes": {"type": "string"},
            },
        },
    },
    {
        "name": "queue_enqueue",
        "description": "Normalize, deduplicate, and enqueue candidate URLs discovered by Scouters or Harvesters.",
        "inputSchema": {
            "type": "object",
            "required": ["items"],
            "properties": {
                "scouter_id": {"type": "string"},
                "wave_id": {"type": "integer"},
                "queries_run": {"type": "array", "items": {"type": "string"}},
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
                },
            },
        },
    },
    {
        "name": "queue_update_tier",
        "description": "Update tier_hint (e.g., downgrade pending domain URLs to 'http' after discovering a public JSON API) and record discovered_api.",
        "inputSchema": {
            "type": "object",
            "required": ["tier_hint"],
            "properties": {
                "tier_hint": {"type": "string", "enum": ["auto", "http", "browser"]},
                "domain": {"type": "string"},
                "task_id": {"type": "integer"},
                "discovered_api": {"type": "string"},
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
                    "enum": ["any", "http", "browser", "browser_only"],
                    "default": "any",
                },
                "lease_seconds": {"type": "integer", "default": 120},
                "respect_domain_lock": {"type": "boolean", "default": True},
                "max_per_domain": {
                    "type": "integer",
                    "default": 1,
                    "description": "Allow >1 concurrent HTTP claims on static/API domains (browser tiers always clamp to 1).",
                },
                "wave_id": {"type": "integer"},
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
                "wave_id": {"type": "integer"},
                "worker_id": {"type": "string"},
                "records": {"type": "array", "items": {"type": "object"}},
            },
        },
    },
    {
        "name": "queue_release",
        "description": "Release a claimed task lease and record final status and duration telemetry.",
        "inputSchema": {
            "type": "object",
            "required": ["task_id", "status"],
            "properties": {
                "task_id": {"type": "integer"},
                "status": {
                    "type": "string",
                    "enum": ["done", "partial", "needs_browser", "requeue", "blocked", "stalled", "error"],
                },
                "lease_token": {"type": "string"},
                "reason": {"type": "string"},
                "wave_id": {"type": "integer"},
                "discovered_api": {"type": "string"},
                "tier_used": {"type": "string"},
                "http_status": {
                    "type": "integer",
                    "description": "Optional observed HTTP status (100-599). 401/403/429 increment the per-domain circuit breaker; 3xx redirects do not block.",
                },
            },
        },
    },
    {
        "name": "record_fetch_status",
        "description": "Report an executor-observed HTTP status for shared per-domain circuit breaking (401/403/429 increment counter; 2xx resets; 3xx redirects do not block).",
        "inputSchema": {
            "type": "object",
            "required": ["domain", "http_status"],
            "properties": {
                "domain": {"type": "string"},
                "http_status": {"type": "integer"},
                "reason": {"type": "string"},
            },
        },
    },
    {
        "name": "queue_status",
        "description": "Inspect compact queue counts, pending_by_tier, distinct/claimable domains, wave history, recent queries, and efficiency metrics.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "results_page",
        "description": "Read paginated extracted records for Curator post-processing without loading all raw_evidence blobs at once.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "offset": {"type": "integer", "default": 0},
                "limit": {"type": "integer", "default": 50},
                "domain": {"type": "string"},
                "include_raw_evidence": {"type": "boolean", "default": False},
            },
        },
    },
    {
        "name": "export_report",
        "description": "Export validated results or detailed campaign metrics (jsonl, json, csv, markdown, metrics) inside the workspace.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "format": {
                    "type": "string",
                    "enum": ["jsonl", "json", "csv", "markdown", "metrics"],
                    "default": "jsonl",
                },
                "output_path": {"type": "string"},
            },
        },
    },
]


def call_tool(store: HarvesterStore, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    if name == "wave_start":
        return store.wave_start(
            phase=str(arguments.get("phase", "harvest")),
            workers_dispatched=int(arguments.get("workers_dispatched", 0)),
            notes=arguments.get("notes"),
        )
    if name == "wave_finish":
        return store.wave_finish(
            wave_id=int(arguments["wave_id"]),
            notes=arguments.get("notes"),
        )
    if name == "queue_enqueue":
        if "items" not in arguments or not isinstance(arguments["items"], list):
            raise ValueError(
                "Missing required list argument 'items' (expected {'items': [{'url': 'https://...'}]})"
            )
        wave_id = arguments.get("wave_id")
        return store.enqueue(
            items=arguments["items"],
            scouter_id=arguments.get("scouter_id"),
            queries_run=arguments.get("queries_run"),
            wave_id=int(wave_id) if wave_id is not None else None,
        )
    if name == "queue_update_tier":
        task_id = arguments.get("task_id")
        return store.update_tier(
            tier_hint=str(arguments["tier_hint"]),
            domain=arguments.get("domain"),
            task_id=int(task_id) if task_id is not None else None,
            discovered_api=arguments.get("discovered_api"),
        )
    if name == "queue_claim":
        wave_id = arguments.get("wave_id")
        return store.claim(
            worker_id=str(arguments["worker_id"]),
            tier=str(arguments.get("tier", "any")),
            lease_seconds=int(arguments.get("lease_seconds", 120)),
            respect_domain_lock=bool(arguments.get("respect_domain_lock", True)),
            wave_id=int(wave_id) if wave_id is not None else None,
            max_per_domain=int(arguments.get("max_per_domain", 1)),
        )
    if name == "results_submit":
        if "records" not in arguments or not isinstance(arguments["records"], list):
            raise ValueError(
                "Missing required list argument 'records' (expected {'records': [{...}]})"
            )
        task_id = arguments.get("task_id")
        wave_id = arguments.get("wave_id")
        return store.submit_results(
            records=arguments["records"],
            task_id=int(task_id) if task_id is not None else None,
            wave_id=int(wave_id) if wave_id is not None else None,
            worker_id=arguments.get("worker_id"),
        )
    if name == "queue_release":
        wave_id = arguments.get("wave_id")
        http_status = arguments.get("http_status")
        return store.release(
            task_id=int(arguments["task_id"]),
            status=str(arguments["status"]),
            lease_token=arguments.get("lease_token"),
            reason=arguments.get("reason"),
            wave_id=int(wave_id) if wave_id is not None else None,
            discovered_api=arguments.get("discovered_api"),
            tier_used=arguments.get("tier_used"),
            http_status=http_status,
        )
    if name == "record_fetch_status":
        return store.record_fetch_status(
            domain=str(arguments["domain"]),
            http_status=arguments["http_status"],
            reason=arguments.get("reason"),
        )
    if name == "queue_status":
        return store.status()
    if name == "results_page":
        return store.results_page(
            offset=int(arguments.get("offset", 0)),
            limit=int(arguments.get("limit", 50)),
            domain=arguments.get("domain"),
            include_raw_evidence=bool(arguments.get("include_raw_evidence", False)),
        )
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
                    "serverInfo": {"name": "harvester-queue", "version": "1.2.0"},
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


def _parse_optional_int_env(name: str) -> int | None:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return None
    return int(raw)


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
        help="SQLite queue database path relative to --root or absolute (use data/<campaign>.db to isolate campaigns)",
    )
    parser.add_argument(
        "--schema",
        default=os.environ.get("HARVESTER_SCHEMA", "schemas/output.schema.json"),
        help="JSON schema path relative to --root or absolute",
    )
    parser.add_argument(
        "--max-waves",
        type=int,
        default=_parse_optional_int_env("HARVESTER_MAX_WAVES"),
        help="Optional hard cap on total waves stored in this DB (default: unlimited)",
    )
    parser.add_argument(
        "--max-concurrent-browsers",
        type=int,
        default=_parse_optional_int_env("HARVESTER_MAX_CONCURRENT_BROWSERS"),
        help="Optional global cap on concurrent running browser leases (default: unlimited)",
    )
    parser.add_argument(
        "--max-active-leases",
        type=int,
        default=_parse_optional_int_env("HARVESTER_MAX_ACTIVE_LEASES"),
        help="Optional global cap on concurrent running leases across all tiers (default: unlimited)",
    )
    env_block_after = _parse_optional_int_env("HARVESTER_BLOCK_AFTER_HTTP_ERRORS")
    parser.add_argument(
        "--block-after-http-errors",
        type=int,
        default=env_block_after if env_block_after is not None else 2,
        help="Consecutive reported 401/403/429 responses before blocking a domain (default: 2; use 1 for strict pilots)",
    )
    args = parser.parse_args()

    root_dir = Path(args.root).resolve()
    db_path = Path(args.db) if Path(args.db).is_absolute() else root_dir / args.db
    schema_path = (
        Path(args.schema) if Path(args.schema).is_absolute() else root_dir / args.schema
    )

    store = HarvesterStore(
        root_dir=root_dir,
        db_path=db_path,
        schema_path=schema_path,
        max_waves=args.max_waves,
        max_concurrent_browsers=args.max_concurrent_browsers,
        max_active_leases=args.max_active_leases,
        block_after_consecutive_http_errors=args.block_after_http_errors,
    )
    serve_stdio(store)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
