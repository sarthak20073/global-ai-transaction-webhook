import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path


class EventStore:
    def __init__(self, db_path: Path):
        self.db_path = db_path
        self._lock = threading.Lock()
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=5.0)
        conn.execute("PRAGMA journal_mode=WAL;")
        return conn

    def _init_db(self) -> None:
        with self._lock:
            with self._connect() as conn:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS processed_events (
                        event_id TEXT PRIMARY KEY,
                        transaction_id TEXT NOT NULL,
                        processed_at_utc TEXT NOT NULL
                    )
                    """
                )
                conn.commit()

    def is_processed(self, event_id: str) -> bool:
        with self._lock:
            with self._connect() as conn:
                cur = conn.execute(
                    "SELECT 1 FROM processed_events WHERE event_id = ? LIMIT 1",
                    (event_id,),
                )
                return cur.fetchone() is not None

    def mark_processed(self, event_id: str, transaction_id: str) -> bool:
        now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        with self._lock:
            with self._connect() as conn:
                cur = conn.execute(
                    """
                    INSERT OR IGNORE INTO processed_events
                        (event_id, transaction_id, processed_at_utc)
                    VALUES (?, ?, ?)
                    """,
                    (event_id, transaction_id, now_utc),
                )
                conn.commit()
                return cur.rowcount == 1