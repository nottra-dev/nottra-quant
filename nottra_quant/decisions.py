"""Persistent decision log.

Every candle the strategy looks at produces one row: enter, exit or hold.
The row keeps the timestamp, the price, the signal, the indicators that were
used, the reason for the decision and, once the matching exit is known, the
outcome. The store is SQLite, so it survives a restart and any other program
can read it.

The log is written only when ``NOTTRA_LOG_DECISIONS`` is set (or when a
strategy calls the writer directly), so normal backtests stay quiet.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS decisions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    pair TEXT NOT NULL,
    signal TEXT NOT NULL CHECK (signal IN ('enter', 'exit', 'hold')),
    price REAL,
    indicators TEXT NOT NULL DEFAULT '{}',
    reason TEXT NOT NULL DEFAULT '',
    trade_id TEXT,
    outcome TEXT,
    outcome_pct REAL,
    recorded_at TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS decisions_once ON decisions (ts, pair);
CREATE INDEX IF NOT EXISTS decisions_signal ON decisions (signal);
CREATE TABLE IF NOT EXISTS protection_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    pair TEXT,
    limit_name TEXT NOT NULL,
    reason TEXT NOT NULL,
    recorded_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS protection_events_limit ON protection_events (limit_name);
"""


def now_iso() -> str:
    return datetime.now(UTC).isoformat()


@dataclass(frozen=True)
class Decision:
    ts: str
    pair: str
    signal: str
    price: float | None
    indicators: dict[str, Any]
    reason: str
    trade_id: str | None = None
    outcome: str | None = None
    outcome_pct: float | None = None


class DecisionLog:
    """Small SQLite wrapper. One connection, autocommit, no hidden state."""

    def __init__(self, path: str | Path = "paper/decisions.sqlite") -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(self.path)
        self.connection.row_factory = sqlite3.Row
        self.connection.executescript(SCHEMA)
        self.connection.commit()

    def close(self) -> None:
        self.connection.close()

    def __enter__(self) -> DecisionLog:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    def record(
        self,
        ts: str | datetime,
        pair: str,
        signal: str,
        price: float | None,
        indicators: dict[str, Any] | None = None,
        reason: str = "",
        trade_id: str | None = None,
    ) -> bool:
        """Write one decision. Returns False when the row already exists.

        The unique index on (ts, pair) makes the writer idempotent: Freqtrade
        calls the strategy again on the same closed candle, and that must not
        duplicate the row.
        """
        if signal not in ("enter", "exit", "hold"):
            raise ValueError(f"unknown signal: {signal}")
        stamp = ts.isoformat() if isinstance(ts, datetime) else str(ts)
        payload = json.dumps(indicators or {}, sort_keys=True, default=str)
        cursor = self.connection.execute(
            "INSERT OR IGNORE INTO decisions "
            "(ts, pair, signal, price, indicators, reason, trade_id, recorded_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (stamp, pair, signal, price, payload, reason, trade_id, now_iso()),
        )
        self.connection.commit()
        return cursor.rowcount > 0

    def attach_outcomes(self) -> int:
        """Fill the outcome of every entry with the next exit of the same pair.

        The exit price and the entry price give the percentage result. The row
        stays 'unknown' when no exit follows inside the log.
        """
        rows = self.connection.execute(
            "SELECT id, ts, pair, price FROM decisions WHERE signal = 'enter' ORDER BY ts"
        ).fetchall()
        updated = 0
        for row in rows:
            exit_row = self.connection.execute(
                "SELECT ts, price FROM decisions WHERE pair = ? AND signal = 'exit' "
                "AND ts > ? ORDER BY ts LIMIT 1",
                (row["pair"], row["ts"]),
            ).fetchone()
            if exit_row is None or not row["price"] or not exit_row["price"]:
                continue
            change = (float(exit_row["price"]) / float(row["price"]) - 1.0) * 100.0
            outcome = "win" if change > 0 else "loss"
            self.connection.execute(
                "UPDATE decisions SET outcome = ?, outcome_pct = ? WHERE id = ?",
                (outcome, change, row["id"]),
            )
            updated += 1
        self.connection.commit()
        return updated

    def record_protection(
        self, ts: str | datetime, pair: str, limit: str, reason: str
    ) -> None:
        """One row per refusal, in the same database as the decisions."""
        stamp = ts.isoformat() if isinstance(ts, datetime) else str(ts)
        self.connection.execute(
            "INSERT INTO protection_events (ts, pair, limit_name, reason, recorded_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (stamp, pair, limit, reason, now_iso()),
        )
        self.connection.commit()

    def protection_events(self, limit: int = 20) -> list[dict[str, Any]]:
        rows = self.connection.execute(
            "SELECT ts, pair, limit_name, reason FROM protection_events "
            "ORDER BY ts DESC LIMIT ?",
            (int(limit),),
        ).fetchall()
        return [dict(row) for row in rows]

    def protection_events_since(self, start: str, end: str) -> list[dict[str, Any]]:
        """Block 16: protection events inside [start, end] ISO window."""
        rows = self.connection.execute(
            "SELECT ts, pair, limit_name, reason FROM protection_events "
            "WHERE ts >= ? AND ts <= ? ORDER BY ts",
            (start, end),
        ).fetchall()
        return [dict(row) for row in rows]

    def rows(self, limit: int | None = None, signal: str | None = None) -> list[Decision]:
        query = "SELECT * FROM decisions"
        params: list[Any] = []
        if signal:
            query += " WHERE signal = ?"
            params.append(signal)
        query += " ORDER BY ts DESC"
        if limit:
            query += " LIMIT ?"
            params.append(int(limit))
        return [
            Decision(
                ts=row["ts"],
                pair=row["pair"],
                signal=row["signal"],
                price=row["price"],
                indicators=json.loads(row["indicators"] or "{}"),
                reason=row["reason"],
                trade_id=row["trade_id"],
                outcome=row["outcome"],
                outcome_pct=row["outcome_pct"],
            )
            for row in self.connection.execute(query, params).fetchall()
        ]

    def summary(self) -> dict[str, Any]:
        counts = {
            row["signal"]: row["n"]
            for row in self.connection.execute(
                "SELECT signal, COUNT(*) AS n FROM decisions GROUP BY signal"
            ).fetchall()
        }
        outcomes = {
            row["outcome"] or "unknown": row["n"]
            for row in self.connection.execute(
                "SELECT outcome, COUNT(*) AS n FROM decisions "
                "WHERE signal = 'enter' GROUP BY outcome"
            ).fetchall()
        }
        closed = [
            row["outcome_pct"]
            for row in self.connection.execute(
                "SELECT outcome_pct FROM decisions WHERE outcome_pct IS NOT NULL"
            ).fetchall()
        ]
        mean = sum(closed) / len(closed) if closed else None
        blocks = {
            row["limit_name"]: row["n"]
            for row in self.connection.execute(
                "SELECT limit_name, COUNT(*) AS n FROM protection_events "
                "GROUP BY limit_name"
            ).fetchall()
        }
        return {
            "decisions": counts,
            "entries_by_outcome": outcomes,
            "closed_entries": len(closed),
            "mean_outcome_pct": mean,
            "protection_blocks": blocks,
            "first_ts": self._scalar("SELECT MIN(ts) FROM decisions"),
            "last_ts": self._scalar("SELECT MAX(ts) FROM decisions"),
        }

    def _scalar(self, query: str) -> Any:
        row = self.connection.execute(query).fetchone()
        return row[0] if row else None
