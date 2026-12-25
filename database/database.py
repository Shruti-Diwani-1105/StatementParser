"""SQLite database manager for conversion history and user preferences (privacy-safe)."""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from config.settings import DB_PATH, DEFAULT_PREFERENCES


class AppDatabase:
    """Thread-safe SQLite manager storing conversion history and application settings."""

    def __init__(self, db_path: Path = DB_PATH) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS conversions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    job_id TEXT NOT NULL,
                    file_name TEXT NOT NULL,
                    bank_code TEXT NOT NULL,
                    bank_name TEXT NOT NULL,
                    pdf_type TEXT NOT NULL,
                    processing_date TEXT NOT NULL,
                    transaction_count INTEGER NOT NULL DEFAULT 0,
                    valid_count INTEGER NOT NULL DEFAULT 0,
                    review_count INTEGER NOT NULL DEFAULT 0,
                    failed_count INTEGER NOT NULL DEFAULT 0,
                    status TEXT NOT NULL,
                    export_path TEXT DEFAULT '',
                    error_message TEXT DEFAULT ''
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS preferences (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                )
                """
            )
            conn.commit()

    def record_conversion(
        self,
        job_id: str,
        file_name: str,
        bank_code: str,
        bank_name: str,
        pdf_type: str,
        transaction_count: int,
        valid_count: int,
        review_count: int,
        failed_count: int,
        status: str,
        export_path: str = "",
        error_message: str = "",
    ) -> int:
        now_iso = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO conversions (
                    job_id, file_name, bank_code, bank_name, pdf_type,
                    processing_date, transaction_count, valid_count,
                    review_count, failed_count, status, export_path, error_message
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    job_id,
                    file_name,
                    bank_code,
                    bank_name,
                    pdf_type,
                    now_iso,
                    int(transaction_count),
                    int(valid_count),
                    int(review_count),
                    int(failed_count),
                    status,
                    export_path or "",
                    error_message or "",
                ),
            )
            conn.commit()
            return int(cur.lastrowid or 0)

    def update_export_path(self, job_id: str, export_path: str) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                "UPDATE conversions SET export_path = ? WHERE job_id = ?",
                (export_path, job_id),
            )
            conn.commit()

    def get_recent_history(self, limit: int = 25) -> List[Dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM conversions ORDER BY id DESC LIMIT ?",
                (int(limit),),
            ).fetchall()
            return [dict(row) for row in rows]

    def get_dashboard_stats(self) -> Dict[str, Any]:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                """
                SELECT
                    COUNT(*) AS total_pdfs,
                    COALESCE(SUM(transaction_count), 0) AS total_transactions,
                    COALESCE(SUM(CASE WHEN status IN ('success', 'partial') THEN 1 ELSE 0 END), 0) AS successful_conversions,
                    COALESCE(SUM(CASE WHEN status = 'failed' THEN 1 ELSE 0 END), 0) AS failed_conversions
                FROM conversions
                """
            ).fetchone()
            return {
                "total_pdfs": int(row["total_pdfs"]),
                "total_transactions": int(row["total_transactions"]),
                "successful_conversions": int(row["successful_conversions"]),
                "failed_conversions": int(row["failed_conversions"]),
            }

    def delete_conversion(self, conversion_id: int) -> int:
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM conversions WHERE id = ?",
                (int(conversion_id),),
            )
            conn.commit()
            return cur.rowcount

    def clear_history(self) -> int:
        with self._lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM conversions")
            conn.commit()
            return cur.rowcount

    def get_preferences(self) -> Dict[str, Any]:
        prefs = dict(DEFAULT_PREFERENCES)
        with self._lock, self._connect() as conn:
            rows = conn.execute("SELECT key, value FROM preferences").fetchall()
            for row in rows:
                try:
                    prefs[row["key"]] = json.loads(row["value"])
                except json.JSONDecodeError:
                    prefs[row["key"]] = row["value"]
        return prefs

    def save_preferences(self, updates: Dict[str, Any]) -> Dict[str, Any]:
        with self._lock, self._connect() as conn:
            for key, val in updates.items():
                if key not in DEFAULT_PREFERENCES:
                    continue
                conn.execute(
                    "INSERT INTO preferences (key, value) VALUES (?, ?) "
                    "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                    (key, json.dumps(val)),
                )
            conn.commit()
        return self.get_preferences()
