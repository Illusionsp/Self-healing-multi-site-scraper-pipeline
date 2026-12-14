from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Generator, List, Optional

from config.settings import Settings
from core.models import ProductRecord, utcnow


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS scraper_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    site_id TEXT NOT NULL,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    status TEXT NOT NULL,
    pages_scraped INTEGER DEFAULT 0,
    selector_version_used TEXT,
    heal_count INTEGER DEFAULT 0,
    latency_ms REAL DEFAULT 0,
    uptime_pct REAL DEFAULT 100.0,
    notes TEXT
);

CREATE TABLE IF NOT EXISTS page_checkpoints (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    site_id TEXT NOT NULL,
    url TEXT NOT NULL UNIQUE,
    last_status TEXT NOT NULL,
    last_run_id INTEGER,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS products (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    site_id TEXT NOT NULL,
    url TEXT NOT NULL,
    title TEXT NOT NULL,
    category TEXT NOT NULL,
    currency TEXT NOT NULL,
    availability TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS price_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id INTEGER NOT NULL,
    price REAL NOT NULL,
    currency TEXT NOT NULL,
    scraped_at TEXT NOT NULL,
    FOREIGN KEY(product_id) REFERENCES products(id)
);

CREATE TABLE IF NOT EXISTS heal_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    site_id TEXT NOT NULL,
    url TEXT NOT NULL,
    tier INTEGER NOT NULL,
    reason TEXT NOT NULL,
    selector_version_used TEXT,
    success INTEGER NOT NULL,
    notes TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS dom_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    site_id TEXT NOT NULL,
    url TEXT NOT NULL,
    drift_detected INTEGER NOT NULL,
    old_fingerprint TEXT,
    new_fingerprint TEXT NOT NULL,
    completeness REAL NOT NULL,
    created_at TEXT NOT NULL
);
"""


class Database:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.settings.ensure_dirs()
        self._init_db()

    @contextmanager
    def connect(self) -> Generator[sqlite3.Connection, None, None]:
        conn = sqlite3.connect(self.settings.db_path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def _init_db(self) -> None:
        with self.connect() as conn:
            conn.executescript(SCHEMA_SQL)

    def start_run(self, site_id: str) -> int:
        with self.connect() as conn:
            cur = conn.execute(
                "INSERT INTO scraper_runs(site_id, started_at, status) VALUES (?, ?, ?)",
                (site_id, utcnow().isoformat(), "running"),
            )
            return int(cur.lastrowid)

    def finish_run(
        self,
        run_id: int,
        status: str,
        pages_scraped: int,
        selector_version_used: Optional[str],
        heal_count: int,
        latency_ms: float,
        uptime_pct: float,
        notes: str = "",
    ) -> None:
        with self.connect() as conn:
            conn.execute(
                """UPDATE scraper_runs
                   SET finished_at=?, status=?, pages_scraped=?, selector_version_used=?, heal_count=?, latency_ms=?, uptime_pct=?, notes=?
                   WHERE id=?""",
                (utcnow().isoformat(), status, pages_scraped, selector_version_used, heal_count, latency_ms, uptime_pct, notes, run_id),
            )

    def checkpoint_done(self, site_id: str, url: str, run_id: int) -> None:
        with self.connect() as conn:
            conn.execute(
                """INSERT INTO page_checkpoints(site_id, url, last_status, last_run_id, updated_at)
                   VALUES (?, ?, 'done', ?, ?)
                   ON CONFLICT(url) DO UPDATE SET last_status='done', last_run_id=excluded.last_run_id, updated_at=excluded.updated_at""",
                (site_id, url, run_id, utcnow().isoformat()),
            )

    def is_done(self, site_id: str, url: str) -> bool:
        with self.connect() as conn:
            row = conn.execute("SELECT last_status FROM page_checkpoints WHERE site_id=? AND url=?", (site_id, url)).fetchone()
            return bool(row and row["last_status"] == "done")

    def reset_checkpoints(self, site_id: str | None = None) -> None:
        """Force a full re-scrape for a site (or all sites)."""
        with self.connect() as conn:
            if site_id:
                conn.execute("DELETE FROM page_checkpoints WHERE site_id=?", (site_id,))
            else:
                conn.execute("DELETE FROM page_checkpoints")

    def upsert_product_and_price(self, site_id: str, record: ProductRecord) -> None:
        with self.connect() as conn:
            row = conn.execute("SELECT id FROM products WHERE site_id=? AND url=?", (site_id, record.url)).fetchone()
            if row:
                product_id = int(row["id"])
                conn.execute(
                    "UPDATE products SET title=?, category=?, currency=?, availability=? WHERE id=?",
                    (record.title, record.category, record.currency, record.availability, product_id),
                )
            else:
                cur = conn.execute(
                    "INSERT INTO products(site_id, url, title, category, currency, availability, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (site_id, record.url, record.title, record.category, record.currency, record.availability, utcnow().isoformat()),
                )
                product_id = int(cur.lastrowid)
            conn.execute(
                "INSERT INTO price_history(product_id, price, currency, scraped_at) VALUES (?, ?, ?, ?)",
                (product_id, record.price, record.currency, record.scraped_at.isoformat()),
            )

    def log_heal_event(self, site_id: str, url: str, tier: int, reason: str, selector_version_used: Optional[str], success: bool, notes: str) -> None:
        with self.connect() as conn:
            conn.execute(
                """INSERT INTO heal_events(site_id, url, tier, reason, selector_version_used, success, notes, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (site_id, url, tier, reason, selector_version_used, 1 if success else 0, notes, utcnow().isoformat()),
            )

    def log_dom_event(self, site_id: str, url: str, drift_detected: bool, old_fp: Optional[str], new_fp: str, completeness: float) -> None:
        with self.connect() as conn:
            conn.execute(
                """INSERT INTO dom_events(site_id, url, drift_detected, old_fingerprint, new_fingerprint, completeness, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (site_id, url, 1 if drift_detected else 0, old_fp, new_fp, completeness, utcnow().isoformat()),
            )

    def fetch_summary(self) -> Dict[str, Any]:
        with self.connect() as conn:
            runs = conn.execute("SELECT * FROM scraper_runs ORDER BY id DESC LIMIT 200").fetchall()
            heals = conn.execute("SELECT * FROM heal_events ORDER BY id DESC LIMIT 200").fetchall()
            doms = conn.execute("SELECT * FROM dom_events ORDER BY id DESC LIMIT 200").fetchall()
            price_rows = conn.execute(
                """SELECT p.site_id, p.category, ph.price, ph.currency, ph.scraped_at
                   FROM price_history ph JOIN products p ON p.id = ph.product_id
                   ORDER BY ph.id DESC LIMIT 500"""
            ).fetchall()
            prod_count = conn.execute("SELECT COUNT(*) AS c FROM products").fetchone()["c"]
            return {
                "runs": [dict(r) for r in runs],
                "heals": [dict(h) for h in heals],
                "dom_events": [dict(d) for d in doms],
                "prices": [dict(p) for p in price_rows],
                "product_count": prod_count,
            }