"""SQLite persistence layer for ESP-IDF IoT Version & Vulnerability Monitor."""

from __future__ import annotations

import json
import os
import sqlite3
import threading
from typing import Any, Dict, List, Optional


class Storage:
    """Thread-safe SQLite store for IoT reports, device snapshots, and API caches."""

    def __init__(self, db_path: str) -> None:
        self.db_path = db_path
        os.makedirs(os.path.dirname(db_path), exist_ok=True)
        self._lock = threading.RLock()
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._lock, self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS reports (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    received_at TEXT NOT NULL,
                    received_at_display TEXT NOT NULL,
                    device_id TEXT NOT NULL,
                    firmware_version TEXT NOT NULL,
                    parsed_version TEXT,
                    device_sha256 TEXT NOT NULL,
                    latest_version TEXT,
                    latest_sha256 TEXT,
                    latest_commit_sha TEXT,
                    hash_match INTEGER NOT NULL DEFAULT 0,
                    hash_match_type TEXT,
                    version_match INTEGER NOT NULL DEFAULT 0,
                    status TEXT NOT NULL,
                    status_reason TEXT NOT NULL,
                    comparison_mode TEXT NOT NULL DEFAULT 'strict_hash',
                    vuln_count INTEGER NOT NULL DEFAULT 0,
                    critical_count INTEGER NOT NULL DEFAULT 0,
                    high_count INTEGER NOT NULL DEFAULT 0,
                    medium_count INTEGER NOT NULL DEFAULT 0,
                    low_count INTEGER NOT NULL DEFAULT 0,
                    vulnerabilities_json TEXT NOT NULL DEFAULT '[]',
                    changelog_json TEXT NOT NULL DEFAULT '{}'
                );

                CREATE INDEX IF NOT EXISTS idx_reports_device_time
                    ON reports (device_id, id DESC);
                CREATE INDEX IF NOT EXISTS idx_reports_received_at
                    ON reports (id DESC);
                """
            )
            # Safe schema migration for databases created before changelog_json existed
            cols = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(reports)").fetchall()
            }
            if "changelog_json" not in cols:
                conn.execute(
                    "ALTER TABLE reports ADD COLUMN changelog_json TEXT NOT NULL DEFAULT '{}'"
                )
            conn.commit()

    # ------------------------------------------------------------------
    # Settings & persistent cache helpers
    # ------------------------------------------------------------------
    def get_setting(self, key: str, default: Optional[str] = None) -> Optional[str]:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT value FROM settings WHERE key = ?", (key,)
            ).fetchone()
            return row["value"] if row else default

    def set_setting(self, key: str, value: str, updated_at: str) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO settings (key, value, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET
                    value = excluded.value,
                    updated_at = excluded.updated_at
                """,
                (key, value, updated_at),
            )
            conn.commit()

    def get_json_cache(self, key: str) -> Optional[Dict[str, Any]]:
        raw = self.get_setting(key)
        if not raw:
            return None
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return None

    def set_json_cache(self, key: str, payload: Dict[str, Any], updated_at: str) -> None:
        self.set_setting(key, json.dumps(payload, ensure_ascii=False), updated_at)

    # ------------------------------------------------------------------
    # Reports CRUD
    # ------------------------------------------------------------------
    def save_report(self, report: Dict[str, Any]) -> Dict[str, Any]:
        vulns_json = json.dumps(report.get("vulnerabilities", []), ensure_ascii=False)
        changelog_json = json.dumps(report.get("changelog") or {}, ensure_ascii=False)
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO reports (
                    received_at, received_at_display, device_id, firmware_version,
                    parsed_version, device_sha256, latest_version, latest_sha256,
                    latest_commit_sha, hash_match, hash_match_type, version_match,
                    status, status_reason, comparison_mode,
                    vuln_count, critical_count, high_count, medium_count, low_count,
                    vulnerabilities_json, changelog_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    report["received_at"],
                    report["received_at_display"],
                    report["device_id"],
                    report["firmware_version"],
                    report.get("parsed_version"),
                    report["device_sha256"],
                    report.get("latest_version"),
                    report.get("latest_sha256"),
                    report.get("latest_commit_sha"),
                    1 if report.get("hash_match") else 0,
                    report.get("hash_match_type"),
                    1 if report.get("version_match") else 0,
                    report["status"],
                    report["status_reason"],
                    report.get("comparison_mode", "strict_hash"),
                    report.get("vuln_count", 0),
                    report.get("critical_count", 0),
                    report.get("high_count", 0),
                    report.get("medium_count", 0),
                    report.get("low_count", 0),
                    vulns_json,
                    changelog_json,
                ),
            )
            conn.commit()
            report_id = cur.lastrowid
        saved = dict(report)
        saved["id"] = report_id
        return saved

    @staticmethod
    def _row_to_report(row: sqlite3.Row, include_vulns: bool = True) -> Dict[str, Any]:
        item: Dict[str, Any] = {
            "id": row["id"],
            "received_at": row["received_at"],
            "received_at_display": row["received_at_display"],
            "device_id": row["device_id"],
            "firmware_version": row["firmware_version"],
            "parsed_version": row["parsed_version"],
            "device_sha256": row["device_sha256"],
            "latest_version": row["latest_version"],
            "latest_sha256": row["latest_sha256"],
            "latest_commit_sha": row["latest_commit_sha"],
            "hash_match": bool(row["hash_match"]),
            "hash_match_type": row["hash_match_type"],
            "version_match": bool(row["version_match"]),
            "status": row["status"],
            "status_reason": row["status_reason"],
            "comparison_mode": row["comparison_mode"],
            "vuln_count": row["vuln_count"],
            "severity_counts": {
                "CRITICAL": row["critical_count"],
                "HIGH": row["high_count"],
                "MEDIUM": row["medium_count"],
                "LOW": row["low_count"],
            },
        }
        if include_vulns:
            try:
                item["vulnerabilities"] = json.loads(row["vulnerabilities_json"] or "[]")
            except json.JSONDecodeError:
                item["vulnerabilities"] = []
            try:
                parsed_cl = json.loads(row["changelog_json"] or "{}")
                item["changelog"] = parsed_cl if parsed_cl else None
            except json.JSONDecodeError:
                item["changelog"] = None
        else:
            try:
                parsed_cl = json.loads(row["changelog_json"] or "{}")
                item["has_changelog"] = bool(
                    parsed_cl and (parsed_cl.get("releases") or parsed_cl.get("commits"))
                )
            except json.JSONDecodeError:
                item["has_changelog"] = False
        return item

    def get_recent_reports(
        self, limit: int = 50, device_id: Optional[str] = None, include_vulns: bool = False
    ) -> List[Dict[str, Any]]:
        with self._lock, self._connect() as conn:
            if device_id:
                rows = conn.execute(
                    "SELECT * FROM reports WHERE device_id = ? ORDER BY id DESC LIMIT ?",
                    (device_id, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM reports ORDER BY id DESC LIMIT ?",
                    (limit,),
                ).fetchall()
        return [self._row_to_report(r, include_vulns=include_vulns) for r in rows]

    def get_report_by_id(self, report_id: int) -> Optional[Dict[str, Any]]:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM reports WHERE id = ?", (report_id,)
            ).fetchone()
        return self._row_to_report(row, include_vulns=True) if row else None

    def get_latest_per_device(self) -> List[Dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                """
                SELECT r.*
                FROM reports r
                INNER JOIN (
                    SELECT device_id, MAX(id) AS max_id
                    FROM reports
                    GROUP BY device_id
                ) latest ON r.id = latest.max_id
                ORDER BY r.id DESC
                """
            ).fetchall()
        return [self._row_to_report(r, include_vulns=True) for r in rows]

    def get_total_reports_count(self) -> int:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) AS cnt FROM reports").fetchone()
            return int(row["cnt"]) if row else 0

    def clear_reports(self) -> int:
        with self._lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM reports")
            conn.commit()
            return cur.rowcount
