"""Agent layer: one proposal per cycle, three filters, a human decides.

The agent reads the live price, the public context (Fear & Greed, funding),
the cached candles (trend, regime), the risk state and the paper positions.
It then writes ONE proposal: action, pair, size and a reason that names the
data it used. No proposal ever opens or closes a position by itself. A person
approves or rejects it on the dashboard, and only an approval enters the
paper broker.

Three filters run in order on every proposal. Each one can stop the proposal
and writes its reason in the log:

1. risk limits (ProtectionGuard.gate + stake cap): a blocked proposal is
   recorded as blocked_risk and never reaches the dashboard as pending;
2. consistency with the active strategy: the proposal must name a strategy
   that is on; a strategy that is off stops the proposal;
3. consensus: the proposal needs a minimum number of agreeing signals
   (trend, mean reversion, context, lab ranking). Below the threshold the
   proposal is recorded as below_consensus.

Memory: when an approved proposal closes, the agent saves why it worked or
failed (the filters, the consensus count, the memory rows it used, and the
measured result). Later proposals read that memory back and the reason cites
it. Nothing is guessed: every number in a reason came from a file or a fetch.

State lives in ``paper/agent_state.json`` (positions of ITS paper broker),
proposals in ``paper/proposals.sqlite``, memory in ``paper/agent_memory.json``.
All writes are atomic (``files.py``) or SQLite transactions.
"""

from __future__ import annotations

import contextlib
import json
import sqlite3
from dataclasses import asdict, dataclass, field
from dataclasses import replace as dc_replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from . import antiloss
from . import context as context_mod
from .decisions import DecisionLog
from .files import atomic_write_json
from .paper import PaperBroker
from .protection import ProtectionGuard, load_limits
from .regime import RegimeLimits, regime_indicators, unstable_mask
from .signals import MEANREV_DEFAULTS, TREND_DEFAULTS, meanrev_entry, trend_entry, trend_exit

ROOT = Path(__file__).resolve().parents[1]
PAPER = ROOT / "paper"
PROPOSALS_DB = PAPER / "proposals.sqlite"
AGENT_STATE = PAPER / "agent_state.json"
MEMORY_PATH = PAPER / "agent_memory.json"
ACTIONS = ("none", "open", "close", "reduce")

SCHEMA = """
CREATE TABLE IF NOT EXISTS proposals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    action TEXT NOT NULL CHECK (action IN ('none','open','close','reduce')),
    pair TEXT NOT NULL,
    strategy TEXT NOT NULL,
    size_pct REAL,
    price REAL,
    reason TEXT NOT NULL,
    consensus INTEGER NOT NULL DEFAULT 0,
    consensus_needed INTEGER NOT NULL DEFAULT 0,
    signals TEXT NOT NULL DEFAULT '{}',
    filters TEXT NOT NULL DEFAULT '{}',
    memory_used TEXT NOT NULL DEFAULT '[]',
    decision_score TEXT NOT NULL DEFAULT '{}',
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending','approved','rejected','blocked_risk','blocked_off','below_consensus','executed','failed','blocked_stale','blocked_volume','blocked_limit','expired')),
    reject_reason TEXT NOT NULL DEFAULT '',
    executed_ts TEXT,
    result_pct REAL,
    result_abs REAL,
    outcome TEXT,
    blocked_rule TEXT NOT NULL DEFAULT '',
    recorded_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS proposals_status ON proposals (status);
CREATE INDEX IF NOT EXISTS proposals_strategy ON proposals (strategy);
"""


def now_iso() -> str:
    return datetime.now(UTC).isoformat()


@dataclass(frozen=True)
class FilterResult:
    name: str
    ok: bool
    reason: str


@dataclass
class Proposal:
    ts: str
    action: str
    pair: str
    strategy: str
    size_pct: float | None
    price: float | None
    reason: str
    consensus: int
    consensus_needed: int
    signals: dict[str, Any] = field(default_factory=dict)
    filters: list[dict[str, Any]] = field(default_factory=list)
    memory_used: list[str] = field(default_factory=list)
    decision_score: dict[str, Any] = field(default_factory=dict)
    status: str = "pending"
    reject_reason: str = ""
    executed_ts: str | None = None
    result_pct: float | None = None
    result_abs: float | None = None
    outcome: str | None = None
    blocked_rule: str = ""
    id: int | None = None

    def as_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["signals"] = self.signals
        data["filters"] = self.filters
        data["memory_used"] = self.memory_used
        return data


class ProposalLog:
    """SQLite store for agent proposals. Same pattern as DecisionLog."""

    def __init__(self, path: str | Path = PROPOSALS_DB) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(self.path)
        self.connection.row_factory = sqlite3.Row
        self.connection.executescript(SCHEMA)
        # Migration for proposals.sqlite files created before Block 12.
        cols = {row[1] for row in self.connection.execute("PRAGMA table_info(proposals)")}
        if "decision_score" not in cols:
            self.connection.execute(
                "ALTER TABLE proposals ADD COLUMN decision_score TEXT NOT NULL DEFAULT '{}'"
            )
        if "blocked_rule" not in cols:
            self.connection.execute(
                "ALTER TABLE proposals ADD COLUMN blocked_rule TEXT NOT NULL DEFAULT ''"
            )
        self.connection.commit()
        # Block 32: old databases carry a CHECK without the new statuses.
        row = self.connection.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='proposals'"
        ).fetchone()
        if row and "expired" not in (row[0] or ""):
            self.connection.execute("ALTER TABLE proposals RENAME TO proposals_old32")
            self.connection.executescript(SCHEMA)
            cols_old = [r[1] for r in self.connection.execute("PRAGMA table_info(proposals_old32)")]
            common = [c[1] for c in self.connection.execute("PRAGMA table_info(proposals)") if c[1] in cols_old]
            collist = ", ".join(common)
            self.connection.execute(f"INSERT OR IGNORE INTO proposals ({collist}) SELECT {collist} FROM proposals_old32")
            self.connection.execute("DROP TABLE proposals_old32")
            self.connection.commit()

    def close(self) -> None:
        self.connection.close()

    def __enter__(self) -> ProposalLog:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    def record(self, proposal: Proposal) -> int:
        cursor = self.connection.execute(
            "INSERT INTO proposals (ts, action, pair, strategy, size_pct, price, reason,"
            " consensus, consensus_needed, signals, filters, memory_used, decision_score, status,"
            " reject_reason, blocked_rule, recorded_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                proposal.ts,
                proposal.action,
                proposal.pair,
                proposal.strategy,
                proposal.size_pct,
                proposal.price,
                proposal.reason,
                proposal.consensus,
                proposal.consensus_needed,
                json.dumps(proposal.signals, sort_keys=True, default=str),
                json.dumps(proposal.filters, sort_keys=True, default=str),
                json.dumps(proposal.memory_used, sort_keys=True, default=str),
                json.dumps(proposal.decision_score, sort_keys=True, default=str),
                proposal.status,
                proposal.reject_reason,
                proposal.blocked_rule,
                now_iso(),
            ),
        )
        self.connection.commit()
        proposal.id = cursor.lastrowid
        return int(cursor.lastrowid or 0)

    def get(self, proposal_id: int) -> Proposal | None:
        row = self.connection.execute(
            "SELECT * FROM proposals WHERE id = ?", (proposal_id,)
        ).fetchone()
        return self._to_proposal(row) if row else None

    def rows(
        self,
        limit: int | None = None,
        status: str | None = None,
        strategy: str | None = None,
    ) -> list[Proposal]:
        query = "SELECT * FROM proposals"
        clauses: list[str] = []
        params: list[Any] = []
        if status:
            clauses.append("status = ?")
            params.append(status)
        if strategy:
            clauses.append("strategy = ?")
            params.append(strategy)
        if clauses:
            query += " WHERE " + " AND ".join(clauses)
        query += " ORDER BY ts DESC, id DESC"
        if limit:
            query += " LIMIT ?"
            params.append(int(limit))
        return [self._to_proposal(row) for row in self.connection.execute(query, params).fetchall()]

    def pending(self, limit: int = 20) -> list[Proposal]:
        return self.rows(limit=limit, status="pending")

    def decide(self, proposal_id: int, approved: bool, reason: str = "") -> Proposal | None:
        proposal = self.get(proposal_id)
        if proposal is None or proposal.status != "pending":
            return proposal
        new_status = "approved" if approved else "rejected"
        self.connection.execute(
            "UPDATE proposals SET status = ?, reject_reason = ? WHERE id = ?",
            (new_status, "" if approved else reason, proposal_id),
        )
        self.connection.commit()
        return self.get(proposal_id)

    def mark_executed(
        self,
        proposal_id: int,
        executed: bool,
        result_pct: float | None = None,
        result_abs: float | None = None,
        outcome: str | None = None,
        note: str = "",
    ) -> Proposal | None:
        proposal = self.get(proposal_id)
        if proposal is None:
            return None
        new_status = "executed" if executed else "failed"
        self.connection.execute(
            "UPDATE proposals SET status = ?, executed_ts = ?, result_pct = ?,"
            " result_abs = ?, outcome = ?, reject_reason = ? WHERE id = ?",
            (
                new_status,
                now_iso() if executed else None,
                result_pct,
                result_abs,
                outcome,
                note,
                proposal_id,
            ),
        )
        self.connection.commit()
        return self.get(proposal_id)

    def summary(self) -> dict[str, Any]:
        counts = {
            row["status"]: row["n"]
            for row in self.connection.execute(
                "SELECT status, COUNT(*) AS n FROM proposals GROUP BY status"
            ).fetchall()
        }
        rows = self.connection.execute(
            "SELECT result_pct, result_abs, outcome FROM proposals"
            " WHERE result_pct IS NOT NULL"
        ).fetchall()
        total_abs = sum(float(row["result_abs"] or 0.0) for row in rows)
        wins = sum(1 for row in rows if (row["outcome"] or "") == "win")
        return {
            "counts": counts,
            "total": sum(counts.values()),
            "approved": counts.get("approved", 0) + counts.get("executed", 0) + counts.get("failed", 0),
            "rejected": counts.get("rejected", 0),
            "blocked_risk": counts.get("blocked_risk", 0),
            "blocked_off": counts.get("blocked_off", 0),
            "below_consensus": counts.get("below_consensus", 0),
            "pending": counts.get("pending", 0),
            "executed": counts.get("executed", 0),
            "measured": len(rows),
            "wins": wins,
            "losses": len(rows) - wins,
            "total_result_abs": round(total_abs, 4),
            "first_ts": self._scalar("SELECT MIN(ts) FROM proposals"),
            "last_ts": self._scalar("SELECT MAX(ts) FROM proposals"),
        }

    def _scalar(self, query: str) -> Any:
        row = self.connection.execute(query).fetchone()
        return row[0] if row else None

    def _to_proposal(self, row: sqlite3.Row) -> Proposal:
        keys = row.keys() if hasattr(row, "keys") else []
        return Proposal(
            ts=row["ts"],
            action=row["action"],
            pair=row["pair"],
            strategy=row["strategy"],
            size_pct=row["size_pct"],
            price=row["price"],
            reason=row["reason"],
            consensus=int(row["consensus"] or 0),
            consensus_needed=int(row["consensus_needed"] or 0),
            signals=json.loads(row["signals"] or "{}"),
            filters=json.loads(row["filters"] or "[]"),
            memory_used=json.loads(row["memory_used"] or "[]"),
            decision_score=json.loads(row["decision_score"] or "{}") if "decision_score" in keys else {},
            status=row["status"],
            reject_reason=row["reject_reason"] or "",
            executed_ts=row["executed_ts"],
            result_pct=row["result_pct"],
            result_abs=row["result_abs"],
            outcome=row["outcome"],
            blocked_rule=(row["blocked_rule"] or "") if "blocked_rule" in keys else "",
            id=int(row["id"]),
        )


def load_memory(path: Path | str = MEMORY_PATH) -> dict[str, Any]:
    target = Path(path)
    if not target.exists():
        return {"available": False, "reason": f"no agent memory at {target.name} yet", "entries": []}
    try:
        payload = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return {"available": False, "reason": f"agent memory unreadable: {exc}", "entries": []}
    entries = payload.get("entries") if isinstance(payload, dict) else None
    if not isinstance(entries, list):
        return {"available": False, "reason": "agent memory has no entries list", "entries": []}
    return {"available": True, "entries": entries, "path": str(target)}


def save_memory_entry(entry: dict[str, Any], path: Path | str = MEMORY_PATH) -> dict[str, Any]:
    """Append one measured lesson. Atomic write; the entry keeps its evidence."""
    target = Path(path)
    current = load_memory(target)
    entries = list(current.get("entries") or [])
    entries.append(entry)
    payload = {"updated_at": now_iso(), "entries": entries}
    atomic_write_json(target, payload)
    return {"available": True, "entries": entries, "path": str(target), "added": 1}


def memory_lesson_for(action: str, memory: dict[str, Any]) -> dict[str, Any] | None:
    """The most recent measured lesson for this action, or None."""
    if not memory.get("available"):
        return None
    for entry in reversed(memory.get("entries") or []):
        if isinstance(entry, dict) and entry.get("action") == action:
            return entry
    return None


def memory_latest(memory: dict[str, Any]) -> dict[str, Any] | None:
    entries = [e for e in (memory.get("entries") or []) if isinstance(e, dict)]
    return entries[-1] if entries else None


def strategy_registry(path: Path | str | None = None) -> dict[str, Any]:
    target = Path(path) if path is not None else ROOT / "reports" / "strategy_lab.json"
    if not target.exists():
        return {
            "available": False,
            "reason": "run nottra-quant strategies first",
            "strategies": {},
        }
    try:
        payload = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return {"available": False, "reason": f"strategy lab file unreadable: {exc}", "strategies": {}}
    raw = payload.get("strategies") or {}
    strategies: dict[str, Any] = {}
    if isinstance(raw, dict):
        items = raw.items()
    else:
        items = [(row.get("name"), row) for row in raw if isinstance(row, dict)]
    best_name: str | None = None
    best_value: float | None = None
    for name, row in items:
        if not name or not isinstance(row, dict):
            continue
        strategies[str(name)] = row
        if name == "BuyHoldRef":
            continue
        value = (row.get("metrics") or {}).get("total_return_pct")
        if value is None:
            value = row.get("total_return_pct")
        if value is not None and (best_value is None or float(value) > best_value):
            best_name, best_value = str(name), float(value)
    return {
        "available": True,
        "path": str(target),
        "generated_at": payload.get("generated_at"),
        "best_by_return": best_name or payload.get("best_by_return"),
        "reference_curve": (raw.get("BuyHoldRef") or {}).get("equity_curve") if isinstance(raw, dict) else None,
        "strategies": strategies,
    }


def lab_on_off(path: Path | str | None = None) -> dict[str, Any]:
    """On/off state per lab strategy, stored in one JSON next to the registry.

    A strategy with no entry is on. Writing goes through the atomic writer.
    """
    target = Path(path) if path is not None else PAPER / "strategy_switches.json"
    registry = strategy_registry()
    stored: dict[str, bool] = {}
    reason = None
    if target.exists():
        try:
            raw = json.loads(target.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                stored = {str(k): bool(v) for k, v in raw.items() if isinstance(v, bool)}
        except (OSError, ValueError) as exc:
            reason = f"switch file unreadable: {exc}"
    switches = {name: stored.get(name, True) for name in names_all(registry)}
    return {
        "available": registry.get("available", False),
        "reason": reason or registry.get("reason"),
        "path": str(target),
        "generated_at": registry.get("generated_at"),
        "best_by_return": registry.get("best_by_return"),
        "strategies": registry.get("strategies") or {},
        "switches": switches,
    }


def names_all(registry: dict[str, Any]) -> list[str]:
    return sorted((registry.get("strategies") or {}).keys())


def set_switch(name: str, on: bool, path: Path | str | None = None) -> dict[str, Any]:
    target = Path(path) if path is not None else PAPER / "strategy_switches.json"
    registry = strategy_registry()
    if not registry.get("available") or name not in (registry.get("strategies") or {}):
        return {"ok": False, "reason": f"unknown strategy: {name}"}
    stored: dict[str, bool] = {}
    if target.exists():
        try:
            raw = json.loads(target.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                stored = {str(k): bool(v) for k, v in raw.items() if isinstance(v, bool)}
        except (OSError, ValueError):
            stored = {}
    stored[name] = bool(on)
    atomic_write_json(target, stored)
    return {"ok": True, "name": name, "on": bool(on), "path": str(target)}


def _context_value(payload: dict[str, Any], *keys: str) -> Any:
    current: Any = payload
    for key in keys:
        if not isinstance(current, dict):
            return None
        current = current.get(key)
    return current


def _num(value: Any) -> float | None:
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def active_strategy(lab: dict[str, Any]) -> str | None:
    """The lab's best row by return, when it is on. Names are the switch keys."""
    if not lab.get("available"):
        return None
    best = lab.get("best_by_return")
    switches = lab_switches(lab)
    if best and switches.get(best, True):
        return str(best)
    for name, _row in (lab.get("strategies") or {}).items():
        if switches.get(name, True):
            return str(name)
    return None


def lab_switches(lab: dict[str, Any]) -> dict[str, bool]:
    return lab.get("switches") or {}


def collect_signals(
    dataframe: Any,
    *,
    fear_greed: dict[str, Any] | None = None,
    funding: dict[str, Any] | None = None,
    lab: dict[str, Any] | None = None,
    strategy: str | None = None,
) -> tuple[dict[str, bool | None], list[str]]:
    """Four signals on the last closed candle. None means not available."""
    signals: dict[str, bool | None] = {
        "trend": None,
        "mean_reversion": None,
        "context": None,
        "lab_best": None,
    }
    notes: list[str] = []
    if dataframe is None or len(dataframe) == 0:
        notes.append("no candles: trend and mean reversion not available")
        return signals, notes
    try:
        entries = trend_entry(dataframe, TREND_DEFAULTS)
        exits = trend_exit(dataframe, TREND_DEFAULTS)
        signals["trend"] = bool(entries.iloc[-1]) and not bool(exits.iloc[-1])
    except Exception as exc:  # noqa: BLE001 - a signal must degrade, not crash
        notes.append(f"trend signal unavailable: {exc.__class__.__name__}")
    try:
        signals["mean_reversion"] = bool(meanrev_entry(dataframe, MEANREV_DEFAULTS).iloc[-1])
    except Exception as exc:  # noqa: BLE001
        notes.append(f"mean reversion signal unavailable: {exc.__class__.__name__}")
    fg = _context_value(fear_greed or {}, "value", "value")
    funding_rate = _num(_context_value(funding or {}, "value", "funding_rate"))
    if fg is None and funding_rate is None:
        notes.append("context signal unavailable: fear and greed and funding both missing")
    else:
        context_ok = True
        if fg is not None:
            context_ok = context_ok and 25 <= float(fg) <= 75
        if funding_rate is not None:
            context_ok = context_ok and abs(funding_rate) <= 0.001
        signals["context"] = bool(context_ok)
    if lab is not None and lab.get("available"):
        best = lab.get("best_by_return")
        switches = lab_switches(lab)
        signals["lab_best"] = bool(strategy is not None and strategy == best and switches.get(best, True))
    else:
        notes.append("lab ranking unavailable: no strategy lab file")
    return signals, notes


def count_consensus(signals: dict[str, Any]) -> int:
    return sum(1 for value in signals.values() if value is True)


def decision_score(
    *,
    regime_label: str | None = None,
    sentiment_score: float | None = None,
    news_available: bool = False,
    news_source: str | None = None,
    news_fetched_at: str | None = None,
    risk_parity_weight: float | None = None,
    risk_parity_source: str | None = None,
    risk_parity_extended_weight: float | None = None,
    risk_parity_extended_source: str | None = None,
    signals: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Block 12 D18 / Block 13 A: one score, real factors with source+time.

    Score in [-1,+1]. Regime .35, sentiment/news .25, risk parity .25,
    signals .15. Missing factor weighs 0 and is declared; never blocks.
    Descriptive only; it never claims to predict the future.

    Block 18: the extended-universe risk parity (crypto + declared
    ETF/stocks, same MA200/cap 0.40 rule) is an extra declared factor with
    weight 0.0, so the historical score series does not change.
    """
    factors: list[dict[str, Any]] = []
    if regime_label is None:
        factors.append({"name": "regime", "value": None, "weight": 0.35,
                        "contribution": 0.0, "available": False,
                        "note": "non disponibile: regime non disponibile"})
    else:
        value = 1.0 if str(regime_label).lower().startswith("calm") or str(regime_label) == "calmo" else -1.0
        factors.append({"name": "regime", "value": value, "weight": 0.35,
                        "contribution": round(0.35 * value, 4), "available": True,
                        "note": str(regime_label)})
    if sentiment_score is None:
        factors.append({"name": "sentiment_news", "value": None, "weight": 0.25,
                        "contribution": 0.0, "available": False,
                        "source": None, "fetched_at": news_fetched_at,
                        "note": "non disponibile: news RSS e Fear & Greed non disponibili"})
    else:
        value = max(-1.0, min(1.0, float(sentiment_score)))
        note = (f"news RSS disponibili ({news_source or 'fonte RSS'}), raccolta {news_fetched_at or 'ora non dichiarata'}"
                if news_available else "solo Fear & Greed (news RSS non disponibili)")
        factors.append({"name": "sentiment_news", "value": round(value, 4), "weight": 0.25,
                        "contribution": round(0.25 * value, 4), "available": True,
                        "source": news_source, "fetched_at": news_fetched_at, "note": note})
    if risk_parity_weight is None:
        factors.append({"name": "risk_parity", "value": None, "weight": 0.25,
                        "contribution": 0.0, "available": False, "source": risk_parity_source,
                        "note": "non disponibile: peso risk parity non calcolato dai dati del paper"})
    else:
        value = max(-1.0, min(1.0, float(risk_parity_weight) * 2.0 - 1.0))
        factors.append({"name": "risk_parity", "value": round(value, 4), "weight": 0.25,
                        "contribution": round(0.25 * value, 4), "available": True,
                        "source": risk_parity_source,
                        "note": f"peso {float(risk_parity_weight):.4f}"})
    if risk_parity_extended_weight is None:
        factors.append({"name": "risk_parity_extended", "value": None, "weight": 0.0,
                        "contribution": 0.0, "available": False, "source": risk_parity_extended_source,
                        "note": "non disponibile: peso universo esteso (Block 18) non calcolato"})
    else:
        value = max(-1.0, min(1.0, float(risk_parity_extended_weight) * 2.0 - 1.0))
        factors.append({"name": "risk_parity_extended", "value": round(value, 4), "weight": 0.0,
                        "contribution": 0.0, "available": True,
                        "source": risk_parity_extended_source,
                        "note": f"peso {float(risk_parity_extended_weight):.4f} (vista Block 18, peso 0.0 nello score)"})
    sig = signals or {}
    measured = [v for v in sig.values() if v is not None]
    if not measured:
        factors.append({"name": "signals", "value": None, "weight": 0.15,
                        "contribution": 0.0, "available": False,
                        "note": "non disponibile: nessun segnale"})
    else:
        share = sum(1 for v in measured if v is True) / len(measured)
        value = share * 2.0 - 1.0
        factors.append({"name": "signals", "value": round(value, 4), "weight": 0.15,
                        "contribution": round(0.15 * value, 4), "available": True,
                        "note": f"{sum(1 for v in measured if v is True)}/{len(measured)} segnali favorevoli"})
    return {"score": max(-1.0, min(1.0, round(sum(f["contribution"] for f in factors), 4))),
            "factors": factors,
            "available_factors": sum(1 for f in factors if f["available"]),
            "note": ("punteggio descrittivo delle condizioni misurate ora; "
                     "non prevede il futuro e non è una promessa di rendimento")}


def decide_action(
    *,
    position: Any,
    entry_signal: bool,
    exit_signal: bool,
    pnl_pct: float | None,
    consensus: int,
    min_consensus: int,
) -> tuple[str, str]:
    if position is not None:
        if exit_signal:
            return "close", "exit signal on the last candle"
        if pnl_pct is not None and pnl_pct <= -2.0:
            return "close", f"paper loss {pnl_pct:.2f}% is at or under -2.00%: protect the paper"
        if pnl_pct is not None and pnl_pct >= 5.0:
            return "reduce", f"paper gain {pnl_pct:.2f}% is at or over +5.00%: take half off"
        return "none", "position open, no exit rule fired"
    if entry_signal and consensus >= min_consensus:
        return "open", "entry signal with consensus at the threshold"
    if entry_signal:
        return "none", "entry signal present but consensus below the threshold"
    return "none", "no entry signal on the last candle"



def run_filters(
    *,
    action: str,
    pair: str,
    strategy: str | None,
    size_pct: float | None,
    consensus: int,
    min_consensus: int,
    guard: ProtectionGuard,
    equity: float,
    now: datetime,
    open_positions: int,
    paused: bool,
    data_ok: bool,
    data_reason: str,
    mode_state: Any = None,
) -> tuple[list[FilterResult], str | None]:
    """Three filters in order. Returns (results, blocking status or None).

    Block 14: the same filters run in paper and live. In live the gate in
    ``mode`` must also pass — a blocked gate stops the proposal as
    blocked_risk before any order path, exactly like a protection.
    """
    results: list[FilterResult] = []
    if action == "none":
        results.append(FilterResult("risk", True, "no order: nothing to check"))
        results.append(FilterResult("strategy", True, f"active strategy: {strategy or 'non disponibile'}"))
        results.append(FilterResult("consensus", True, "no order proposed"))
        return results, None
    if mode_state is not None and getattr(mode_state, "is_live", False):
        from .mode import LiveBlocked, assert_live_allowed

        try:
            assert_live_allowed(mode_state)
        except LiveBlocked as exc:
            results.append(FilterResult("live_gate", False, str(exc)))
            return results, "blocked_risk"
        results.append(FilterResult("live_gate", True, "live gates passed: confirmation, keys, dry-run"))
    block = guard.gate(
        equity,
        now,
        open_positions=open_positions if action == "open" else 0,
        data_ok=data_ok,
        data_reason=data_reason,
        paused=paused,
    )
    if block is not None and action != "open" and block.limit not in ("paused", "kill_switch", "data"):
        # A close or reduce lowers risk. A daily-loss or drawdown block must
        # not trap the position open; only pause, kill switch and stale data
        # stop a risk-reducing proposal.
        results.append(
            FilterResult("risk", True, f"risk-reducing action allowed despite: {block.reason}")
        )
        block = None
    if block is not None:
        results.append(FilterResult("risk", False, block.reason))
        return results, "blocked_risk"
    stake = equity * (size_pct or 0.0)
    allowed, note = guard.allowed_stake(equity, stake)
    if note:
        results.append(FilterResult("risk", False, note))
        return results, "blocked_risk"
    if allowed <= 0 and action == "open":
        results.append(FilterResult("risk", False, "stake cap leaves no room to open"))
        return results, "blocked_risk"
    results.append(FilterResult("risk", True, "within the daily loss, drawdown and stake limits"))
    if not strategy:
        results.append(
            FilterResult("strategy", False, "no active strategy: the lab file is missing or every switch is off")
        )
        return results, "blocked_off"
    results.append(FilterResult("strategy", True, f"consistent with active strategy {strategy}"))
    if consensus < min_consensus:
        results.append(
            FilterResult(
                "consensus",
                False,
                f"{consensus} agreeing signals, need {min_consensus}",
            )
        )
        return results, "below_consensus"
    results.append(
        FilterResult("consensus", True, f"{consensus} agreeing signals, need {min_consensus}")
    )
    return results, None


def build_reason(
    *,
    action: str,
    pair: str,
    strategy: str | None,
    price: float | None,
    signals: dict[str, Any],
    notes: list[str],
    memory_entry: dict[str, Any] | None,
    detail: str,
    size_pct: float | None,
    stake: float | None,
    risk_note: str,
) -> str:
    parts = [f"{action.upper()} {pair}"]
    if action == "open":
        parts.append(
            f"size {size_pct:.0%} = {stake:.2f} USD paper"
            if size_pct is not None and stake is not None
            else "size non disponibile"
        )
    if price is not None:
        parts.append(f"price {price:.2f}")
    parts.append(detail)
    agreed = ", ".join(name for name, value in signals.items() if value is True) or "none"
    parts.append(f"signals agreeing: {agreed}")
    parts.append(f"strategy: {strategy or 'non disponibile'}")
    if memory_entry is not None:
        parts.append(
            f"memory: {memory_entry.get('ts', '?')} -> {memory_entry.get('outcome', '?')} "
            f"({memory_entry.get('result_pct', '?')}%, {memory_entry.get('summary', '')})"
        )
    parts.append(f"risk: {risk_note}")
    if notes:
        parts.append("notes: " + "; ".join(notes))
    return "; ".join(parts)


@dataclass
class AgentConfig:
    min_consensus: int = 2
    size_pct: float = 0.20
    pair: str = "BTC/USDT"

    def validate(self) -> None:
        if self.min_consensus < 1:
            raise ValueError("min_consensus must be at least 1")
        if not 0 < self.size_pct <= 1:
            raise ValueError("size_pct must be in (0, 1]")


def _latest_dataframe(pair: str, data_dir: Path | None) -> tuple[Any, str]:
    from .data import load_cached_ohlcv

    base = Path(data_dir) if data_dir is not None else ROOT / "user_data" / "data" / "coinbase"
    path = base / f"{pair.replace('/', '_')}-1h.feather"
    if not path.exists():
        return None, f"no cached candles at {path.name}"
    try:
        frame = load_cached_ohlcv(path)
    except Exception as exc:  # noqa: BLE001
        return None, f"candles unreadable: {exc.__class__.__name__}"
    if len(frame) < 220:
        return None, f"only {len(frame)} candles, need at least 220 for the signals"
    return frame, ""


def _position_view(broker: PaperBroker, price: float | None) -> dict[str, Any]:
    pos = broker.state.position
    if pos is None:
        return {"open": False}
    view: dict[str, Any] = {
        "open": True,
        "pair": pos.pair,
        "entry_ts": pos.entry_ts,
        "entry_price": pos.entry_price,
        "amount": pos.amount,
        "stake": pos.stake,
        "stop_price": pos.stop_price,
        "take_price": pos.take_price,
    }
    if price is not None and pos.entry_price > 0:
        view["current_price"] = price
        view["pnl_pct"] = (price / pos.entry_price - 1.0) * 100.0
        view["pnl_abs"] = pos.amount * price * (1.0 - broker.fee_rate) - pos.stake
    return view


def _stamp() -> datetime:
    return datetime.now(UTC)


def propose(
    *,
    config: AgentConfig | None = None,
    data_dir: Path | None = None,
    lab: dict[str, Any] | None = None,
    switches: dict[str, Any] | None = None,
    memory: dict[str, Any] | None = None,
    fear_greed: dict[str, Any] | None = None,
    funding: dict[str, Any] | None = None,
    sentiment_payload: dict[str, Any] | None = None,
    risk_parity_prices: Any = None,
    price: float | None = None,
    broker_state_path: Path | str = AGENT_STATE,
    proposals_path: Path | str = PROPOSALS_DB,
    memory_path: Path | str = MEMORY_PATH,
    guard: ProtectionGuard | None = None,
    now: datetime | None = None,
    paused: bool = False,
    decisions_path: Path | str | None = None,
    mode_state: Any = None,
    antiloss_config: antiloss.AntiLossConfig | None = None,
    antiloss_state_path: Path | str | None = None,
    antiloss_state: antiloss.AntiLossState | None = None,
) -> Proposal:
    """One cycle. Writes the proposal, applies the filters, returns it."""
    config = config or AgentConfig()
    config.validate()
    stamp = now or _stamp()
    lab_data = lab if lab is not None else lab_on_off()
    if switches is not None:
        lab_data = {**lab_data, "switches": switches}
    memory_data = memory if memory is not None else load_memory(memory_path)
    strategy = active_strategy(lab_data)
    frame, frame_reason = _latest_dataframe(config.pair, data_dir)
    if price is None and frame is not None and len(frame):
        price = float(frame["close"].iloc[-1])
    fg = fear_greed if fear_greed is not None else context_mod.fear_greed()
    fund = funding if funding is not None else context_mod.derivatives(symbol="BTCUSDT")
    signals, notes = collect_signals(
        frame, fear_greed=fg, funding=fund, lab=lab_data, strategy=strategy
    )
    if frame_reason:
        notes.append(frame_reason)
    consensus = count_consensus(signals)
    broker = PaperBroker(broker_state_path)
    view = _position_view(broker, price)
    entry_signal = bool(signals.get("trend")) or bool(signals.get("mean_reversion"))
    exit_signal = False
    if frame is not None and len(frame):
        try:
            exit_signal = bool(trend_exit(frame, TREND_DEFAULTS).iloc[-1])
        except Exception:  # noqa: BLE001
            exit_signal = False
    action, detail = decide_action(
        position=view if view.get("open") else None,
        entry_signal=entry_signal,
        exit_signal=exit_signal,
        pnl_pct=view.get("pnl_pct"),
        consensus=consensus,
        min_consensus=config.min_consensus,
    )
    if frame is None:
        action = "none"
        detail = "no candles: no proposal can be made"
    limits = load_limits()
    own_guard = guard is None
    if own_guard:
        guard = ProtectionGuard(limits, PAPER / "protection_state.json")
    equity = broker.equity
    data_ok = frame is not None
    data_reason = frame_reason or ""
    size_pct = config.size_pct if action == "open" else None
    if action in ("reduce",) and view.get("open"):
        size_pct = 0.5
    results, blocking = run_filters(
        action=action,
        pair=config.pair,
        strategy=strategy,
        size_pct=size_pct,
        consensus=consensus,
        min_consensus=config.min_consensus,
        guard=guard,
        equity=equity,
        now=stamp,
        open_positions=1 if view.get("open") else 0,
        paused=paused,
        data_ok=data_ok,
        data_reason=data_reason,
        mode_state=mode_state,
    )
    status = blocking or "pending"
    if action == "none":
        status = "pending" if consensus >= config.min_consensus else "below_consensus"
        if frame is None:
            status = "below_consensus"
    blocked_rule = ""
    antiloss_payload: dict[str, Any] | None = None
    antiloss_reason = ""
    if action == "open" and frame is not None:
        al_cfg = antiloss_config if antiloss_config is not None else antiloss.load_config()
        al_state = (
            antiloss_state
            if antiloss_state is not None
            else antiloss.load_state(antiloss_state_path)
        )
        al_features = antiloss.regime_features(frame, al_cfg)
        entry_price = float(price) if price is not None else float(frame["close"].iloc[-1])
        al_result = antiloss.evaluate_entry(
            equity=equity,
            entry=entry_price,
            atr_pct=al_features.get("atr_pct"),
            adx=al_features.get("adx"),
            range_pct=al_features.get("range_pct"),
            now=stamp,
            state=al_state,
            cfg=al_cfg,
            expected_move_pct=al_features.get("atr_pct"),
            source=config.pair,
        )
        if antiloss_state is None:
            antiloss.save_state(al_state, antiloss_state_path)
        for item in al_result["checks"]:
            results.append(
                FilterResult(f"antiloss_{item['rule']}", bool(item["ok"]), item["reason"])
            )
        antiloss_payload = {
            "allowed": al_result["allowed"],
            "blocked_by": al_result["blocked_by"],
            "rule_label": al_result["rule_label"],
            "reason": al_result["reason"],
            "cost": al_result["cost"],
            "regime": al_result["regime"],
            "sizing": al_result["sizing"],
            "features": {
                "atr_pct": al_features.get("atr_pct"),
                "adx": al_features.get("adx"),
                "range_pct": al_features.get("range_pct"),
            },
            "checks": al_result["checks"],
        }
        if not al_result["allowed"]:
            antiloss_reason = al_result["reason"]
            if blocking is None:
                blocking = "blocked_risk"
                status = "blocked_risk"
                blocked_rule = str(al_result["blocked_by"] or "antiloss")
        elif al_result["allowed"] and equity > 0:
            size_pct = float(al_result["sizing"]["stake"]) / float(equity)
            size_pct = max(0.0, min(1.0, size_pct))
    memory_entry = memory_lesson_for(action, memory_data) if action != "none" else None
    if memory_entry is None and action != "none":
        memory_entry = memory_latest(memory_data)
    if memory_entry is not None and action == "open":
        detail = detail + "; memory says the last open was " + str(memory_entry.get("outcome", "?"))
    risk_note = "within limits"
    for item in results:
        if item.name == "risk" and not item.ok:
            risk_note = item.reason
    if blocked_rule and antiloss_reason:
        risk_note = antiloss_reason
    stake = equity * size_pct if size_pct is not None else None
    reason = build_reason(
        action=action,
        pair=config.pair,
        strategy=strategy,
        price=price,
        signals=signals,
        notes=notes,
        memory_entry=memory_entry,
        detail=detail,
        size_pct=size_pct,
        stake=stake,
        risk_note=risk_note,
    )
    proposal = Proposal(
        ts=stamp.isoformat(),
        action=action,
        pair=config.pair,
        strategy=strategy or "none",
        size_pct=size_pct,
        price=price,
        reason=reason,
        consensus=consensus,
        consensus_needed=config.min_consensus,
        signals={key: (None if value is None else bool(value)) for key, value in signals.items()},
        filters=[asdict(item) for item in results],
        memory_used=[str(memory_entry.get("ts"))] if memory_entry else [],
        status=status,
        reject_reason=antiloss_reason if blocked_rule else "",
        blocked_rule=blocked_rule,
    )
    if antiloss_payload is not None:
        proposal.signals["antiloss"] = {
            "allowed": antiloss_payload["allowed"],
            "blocked_by": antiloss_payload["blocked_by"],
            "rule_label": antiloss_payload["rule_label"],
            "reason": antiloss_payload["reason"],
            "sizing": antiloss_payload["sizing"],
            "features": antiloss_payload["features"],
        }
    # Block 12 D18: attach the single decision score with its factors.
    try:
        summary = regime_summary(frame) if frame is not None else {"available": False}
    except Exception:  # noqa: BLE001 - a missing factor is declared, not fatal
        summary = {"available": False}
    fg_value = _num((fg or {}).get("value")) if isinstance(fg, dict) else None
    # Block 13 A1/A2: real news factor (RSS) and real risk-parity weight,
    # measured in this cycle from the same data the paper uses. A factor
    # that cannot be measured stays declared-unavailable; it never blocks.
    news_available = False
    news_source: str | None = None
    news_fetched_at: str | None = None
    sentiment_val = None
    payload = sentiment_payload
    if payload is None:
        try:
            from .sentiment import current_sentiment
            payload = current_sentiment(now=stamp, use_cache=True)
        except Exception:  # noqa: BLE001 - declared in the score, never fatal
            payload = None
    if isinstance(payload, dict):
        news_fetched_at = str(payload.get("news_fetched_at") or "") or stamp.isoformat()
        parts = payload.get("news") or {}
        items_count = parts.get("items_24h")
        errors = payload.get("news_errors") or {}
        if parts.get("component") is not None:
            news_available = True
            sources = sorted({str(i.get("source")) for i in (payload.get("items") or []) if i.get("source")})
            news_source = ", ".join(sources) or "RSS CoinDesk/Cointelegraph"
        elif items_count:
            news_source = "RSS (titoli senza data utilizzabile)"
        if payload.get("score") is not None:
            sentiment_val = max(-1.0, min(1.0, float(payload["score"])))
            if "news" not in (payload.get("components_used") or []):
                news_available = False
        elif errors:
            news_source = f"RSS non disponibile: {sorted(errors)[:2]}"
    if sentiment_val is None and fg_value is not None:
        sentiment_val = max(-1.0, min(1.0, (float(fg_value) - 50.0) / 50.0))
    rp_weight: float | None = None
    rp_source: str | None = None
    rp_extended_weight: float | None = None
    rp_extended_source: str | None = None
    try:
        from .multiasset import ALL_ASSETS
        from .multiasset import load_prices as _load_prices
        from .multiasset_risk import forward_weights as _fw
        prices_frame = risk_parity_prices if risk_parity_prices is not None else _load_prices()
        if prices_frame is not None and len(prices_frame):
            day = prices_frame.index.max()
            weights = _fw(prices_frame, day)
            asset = "BTC" if "BTC" in getattr(prices_frame, "columns", []) else None
            rp_source = f"risk parity congelata MA200/cap 0.40 su dati paper al {day} ({', '.join(ALL_ASSETS)})"
            rp_weight = float(weights.get(asset, 0.0)) if asset else None
            if rp_weight is None:
                rp_source = f"asset BTC assente dai dati paper al {day}"
            try:
                from .extended_universe import extended_symbols as _es
                from .multiasset_risk import forward_weights_extended as _fwe

                ew = _fwe(prices_frame, day)
                rp_extended_weight = float(ew.get(asset, 0.0)) if asset else None
                rp_extended_source = (
                    f"risk parity congelata MA200/cap 0.40, vista universo esteso "
                    f"Block 18 (crypto + {', '.join(_es())}) su dati paper al {day}"
                )
            except Exception:  # noqa: BLE001 - declared, never fatal
                rp_extended_weight, rp_extended_source = (
                    None,
                    "vista universo esteso non disponibile: dati assenti o calcolo fallito",
                )
            # Block 18: same frozen risk parity (MA200, cap 0.40) seen on the
            # extended universe (crypto + declared ETF/stocks). The frozen
            # weight above stays the reference series; this is an extra
            # declared view, never a hidden switch.
    except Exception:  # noqa: BLE001 - declared, never fatal
        rp_weight, rp_source = None, "non disponibile: dati paper assenti o calcolo fallito"
        rp_extended_weight, rp_extended_source = (
            None,
            "vista universo esteso non disponibile: dati assenti o calcolo fallito",
        )
    proposal.decision_score = decision_score(
        regime_label=summary.get("label") if summary.get("available") else None,
        sentiment_score=sentiment_val,
        news_available=news_available,
        news_source=news_source,
        news_fetched_at=news_fetched_at,
        risk_parity_weight=rp_weight,
        risk_parity_source=rp_source,
        risk_parity_extended_weight=rp_extended_weight,
        risk_parity_extended_source=rp_extended_source,
        signals={k: (None if v is None else bool(v)) for k, v in signals.items()},
    )
    if antiloss_payload is not None:
        proposal.decision_score["antiloss"] = antiloss_payload
    log = ProposalLog(proposals_path)
    try:
        log.record(proposal)
        if status == "blocked_risk":
            try:
                target_db = Path(decisions_path) if decisions_path is not None else PAPER / "decisions.sqlite"
                decisions = DecisionLog(target_db)
                decisions.record_protection(stamp, config.pair, "agent_risk", risk_note)
                decisions.close()
            except Exception:  # noqa: BLE001 - the proposal is already recorded
                pass
    finally:
        log.close()
    return proposal


def _execute_open(broker: PaperBroker, proposal: Proposal, when: datetime) -> tuple[bool, str, float | None, float | None, str | None]:
    if proposal.price is None:
        return False, "no price recorded on the proposal", None, None, None
    plan = None
    for source in (proposal.signals, proposal.decision_score):
        if isinstance(source, dict):
            item = source.get("antiloss")
            if isinstance(item, dict) and isinstance(item.get("sizing"), dict):
                plan = item["sizing"]
                break
    stake_amount = plan.get("stake") if plan else None
    stop_pct = plan.get("stop_pct") if plan else None
    pos = broker.open(
        proposal.price, when, proposal.pair,
        stake_amount=stake_amount, stop_pct=stop_pct,
    )
    if pos is None:
        return False, "paper broker refused the entry (risk guard or already open)", None, None, None
    return True, "paper entry opened", None, None, None


def _execute_close(broker: PaperBroker, proposal: Proposal, when: datetime) -> tuple[bool, str, float | None, float | None, str | None]:
    if proposal.price is None:
        return False, "no price recorded on the proposal", None, None, None
    trade = broker.close(proposal.price, when, f"agent {proposal.action}")
    if trade is None:
        return False, "no open paper position to close", None, None, None
    outcome = "win" if trade.pnl_abs > 0 else "loss"
    return True, f"paper closed: {trade.pnl_abs:.2f} USD ({trade.pnl_pct * 100:.2f}%)", trade.pnl_pct * 100.0, trade.pnl_abs, outcome


def _execute_reduce(broker: PaperBroker, proposal: Proposal, when: datetime) -> tuple[bool, str, float | None, float | None, str | None]:
    if proposal.price is None or broker.state.position is None:
        return False, "no open paper position to reduce", None, None, None
    pos = broker.state.position
    keep = pos.amount * 0.5
    sell_amount = pos.amount - keep
    fill = broker._sell_fill(proposal.price)
    gross = sell_amount * fill
    fee = gross * broker.fee_rate
    proceeds = gross - fee
    pos.amount = keep
    pos.stake = pos.stake * 0.5
    broker.state.cash += proceeds
    broker.save()
    return True, f"half closed, proceeds {proceeds:.2f} USD paper", None, None, None


def execute_approved(
    proposal_id: int,
    *,
    proposals_path: Path | str = PROPOSALS_DB,
    broker_state_path: Path | str = AGENT_STATE,
    memory_path: Path | str = MEMORY_PATH,
    now: datetime | None = None,
    mode_state: Any = None,
    guard: Any = None,
    antiloss_config: antiloss.AntiLossConfig | None = None,
    antiloss_state_path: Path | str | None = None,
) -> dict[str, Any]:
    """Run an approved proposal. Never automatic.

    The same run_filters/ProtectionGuard apply in live (Block 14). Local
    calls without mode_state use the paper path exactly as before. The
    dashboard always passes the real mode_state.
    """
    stamp = now or _stamp()
    log = ProposalLog(proposals_path)
    try:
        proposal = log.get(proposal_id)
        if proposal is None:
            return {"ok": False, "reason": f"proposal {proposal_id} not found"}
        if proposal.status != "approved":
            return {"ok": False, "reason": f"proposal {proposal_id} is {proposal.status}, not approved"}
        broker = PaperBroker(broker_state_path)
        if proposal.action == "open" and proposal.size_pct is not None:
            with contextlib.suppress(Exception):
                broker.limits = dc_replace(broker.limits, stake_pct=float(proposal.size_pct))
        # Block 14: in live the gate and the protections are re-checked at
        # execution time. A proposal approved minutes ago must not bypass a
        # protection that fired since. Local/test calls pass mode_state=None
        # and keep the paper path; the dashboard passes the real state.
        if mode_state is not None and getattr(mode_state, "is_live", False):
            from .mode import LiveBlocked, assert_live_allowed

            try:
                assert_live_allowed(mode_state)
            except LiveBlocked as exc:
                executed = log.mark_executed(proposal_id, False, None, None, None, str(exc))
                return {"ok": False, "reason": str(exc), "mode": "live",
                        "proposal": executed.as_dict() if executed else None}
            live_guard = guard or ProtectionGuard(load_limits(), PAPER / "protection_state.json")
            equity_now = broker.equity
            block = live_guard.gate(
                equity_now, stamp,
                open_positions=1 if broker.state.position is not None else 0,
                data_ok=True, data_reason="", paused=False,
            )
            if block is not None and proposal.action == "open":
                reason = f"live blocked by protection at execution: {block.reason}"
                executed = log.mark_executed(proposal_id, False, None, None, None, reason)
                return {"ok": False, "reason": reason, "mode": "live",
                        "protection": block.limit,
                        "proposal": executed.as_dict() if executed else None}
        al_meta = None
        if isinstance(proposal.decision_score, dict):
            candidate = proposal.decision_score.get("antiloss")
            if isinstance(candidate, dict) and isinstance(candidate.get("sizing"), dict):
                al_meta = candidate
        if proposal.action == "open" and al_meta is not None:
            al_cfg = antiloss_config if antiloss_config is not None else antiloss.load_config()
            al_state = antiloss.load_state(antiloss_state_path)
            feats = al_meta.get("features") or {}
            gate = antiloss.evaluate_entry(
                equity=broker.equity,
                entry=float(proposal.price or 0.0),
                atr_pct=feats.get("atr_pct"),
                adx=feats.get("adx"),
                range_pct=feats.get("range_pct"),
                now=stamp,
                state=al_state,
                cfg=al_cfg,
                expected_move_pct=feats.get("atr_pct"),
                source=proposal.pair,
            )
            antiloss.save_state(al_state, antiloss_state_path)
            if not gate["allowed"]:
                reason = gate["reason"]
                executed = log.mark_executed(proposal_id, False, None, None, None, reason)
                return {"ok": False, "reason": reason, "blocked_by": gate["blocked_by"],
                        "proposal": executed.as_dict() if executed else None}
            if isinstance(proposal.signals, dict):
                proposal.signals["antiloss"] = {
                    "allowed": True,
                    "sizing": gate["sizing"],
                    "features": feats,
                }
        if proposal.action == "open":
            ok, detail, pct, absolute, outcome = _execute_open(broker, proposal, stamp)
        elif proposal.action == "close":
            ok, detail, pct, absolute, outcome = _execute_close(broker, proposal, stamp)
        elif proposal.action == "reduce":
            ok, detail, pct, absolute, outcome = _execute_reduce(broker, proposal, stamp)
        else:
            ok, detail, pct, absolute, outcome = True, "no action to execute", None, None, None
        if ok and proposal.action in ("open", "close", "reduce"):
            broker.save()
            # Block 13 B4: true phone alert for a real paper execution.
            with contextlib.suppress(Exception):
                from .notify import notify_quiet as _notify
                _labels = {"open": "Aperta posizione paper", "close": "Chiusa posizione paper",
                           "reduce": "Ridotta posizione paper"}
                _notify(proposal.action, _labels.get(proposal.action, proposal.action),
                        price=proposal.price,
                        reason=f"{proposal.strategy}: {detail}", now=stamp)
        elif not ok and proposal.action in ("open", "close", "reduce"):
            with contextlib.suppress(Exception):
                from .notify import notify_quiet as _notify
                _notify("protection", f"Esecuzione paper fallita ({proposal.action})",
                        price=proposal.price, reason=detail, now=stamp)
        if proposal.action == "close" and ok:
            with contextlib.suppress(Exception):
                al_cfg_close = antiloss_config or antiloss.load_config()
                al_state_close = antiloss.load_state(antiloss_state_path)
                antiloss.record_trade_result(
                    al_state_close, float(absolute or 0.0), stamp, al_cfg_close
                )
                antiloss.save_state(al_state_close, antiloss_state_path)
            save_memory_entry(
                {
                    "ts": proposal.ts,
                    "action": proposal.action,
                    "strategy": proposal.strategy,
                    "outcome": outcome,
                    "result_pct": round(pct, 4) if pct is not None else None,
                    "result_abs": round(absolute, 4) if absolute is not None else None,
                    "summary": "agent close approved by a person; result measured in the paper broker",
                    "consensus": proposal.consensus,
                    "filters": proposal.filters,
                    "memory_used": proposal.memory_used,
                },
                memory_path,
            )
        executed = log.mark_executed(proposal_id, ok, pct, absolute, outcome, detail)
        return {
            "ok": ok,
            "reason": detail,
            "proposal": executed.as_dict() if executed else None,
        }
    finally:
        log.close()


def agent_report_text(path: Path | str = PROPOSALS_DB, memory_path: Path | str = MEMORY_PATH) -> tuple[str, dict[str, Any]]:
    log = ProposalLog(path)
    try:
        summary = log.summary()
        rows = log.rows(limit=200)
    finally:
        log.close()
    memory = load_memory(memory_path)
    lines = [
        "# Agent report: proposals, decisions, measured results",
        "",
        "Paper only. The agent never trades alone: a person approves or rejects",
        "every proposal on the dashboard. Numbers below come from the proposal log.",
        "",
        f"- proposals in total: {summary['total']}",
        f"- approved: {summary['approved']}",
        f"- rejected: {summary['rejected']}",
        f"- blocked by the risk filter: {summary['blocked_risk']}",
        f"- blocked, strategy off: {summary['blocked_off']}",
        f"- below the consensus threshold: {summary['below_consensus']}",
        f"- pending: {summary['pending']}",
        f"- executed in paper: {summary['executed']}",
        f"- measured results (closed): {summary['measured']} ({summary['wins']} wins, {summary['losses']} losses)",
        f"- total measured result: {summary['total_result_abs']:.2f} USD paper",
        f"- first proposal: {summary['first_ts'] or 'non disponibile'}",
        f"- last proposal: {summary['last_ts'] or 'non disponibile'}",
        f"- memory entries: {len(memory.get('entries') or [])}",
        "",
        "## Last proposals",
        "",
    ]
    if not rows:
        lines.append("No proposal yet. Run `nottra-quant agent` once.")
    for row in rows[:20]:
        result = (
            f"{row.result_pct:+.2f}%" if row.result_pct is not None else "not measured yet"
        )
        lines.append(
            f"- {row.ts[:19]} {row.action} {row.pair} [{row.strategy}] "
            f"status={row.status} consensus={row.consensus}/{row.consensus_needed} "
            f"result={result} - {row.reason}"
        )
    if memory.get("entries"):
        lines += ["", "## Agent memory (measured lessons)", ""]
        for entry in memory["entries"][-20:]:
            lines.append(
                f"- {entry.get('ts', '?')} {entry.get('action', '?')} "
                f"-> {entry.get('outcome', '?')} ({entry.get('result_pct', '?')}%)"
                f" consensus={entry.get('consensus', '?')} - {entry.get('summary', '')}"
            )
    return "\n".join(lines) + "\n", summary


def write_agent_report(
    out_path: Path | str = ROOT / "reports" / "agent.md",
    proposals_path: Path | str = PROPOSALS_DB,
    memory_path: Path | str = MEMORY_PATH,
) -> dict[str, Any]:
    text, summary = agent_report_text(proposals_path, memory_path)
    target = Path(out_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    from .files import atomic_write_text

    atomic_write_text(target, text)
    return {"path": str(target), "summary": summary}


def regime_summary(dataframe: Any) -> dict[str, Any]:
    if dataframe is None or len(dataframe) == 0:
        return {"available": False, "reason": "no candles"}
    frame = regime_indicators(dataframe.tail(400))
    row = frame.iloc[-1]
    blocked = bool(unstable_mask(dataframe.tail(400), RegimeLimits()).iloc[-1])
    return {
        "available": True,
        "atr_pct": round(float(row["atr_pct"]), 4),
        "adx": round(float(row["adx"]), 2),
        "label": "instabile" if blocked else "calmo",
    }


# ---------------------------------------------------------------------------
# Block 32: scanner-driven agent. Reads the scanner ranking, reads free
# RSS news, writes ONE paper proposal with a three-part explanation, and
# stops at declared limits. It never trades by itself: approval is human.
# ---------------------------------------------------------------------------

AGENT32_STRATEGY = "scanner-agent"
AGENT32_MAX_PER_DAY = 3
AGENT32_EXPIRE_HOURS = 24.0

PAIR_BY_ASSET: dict[str, str] = {
    "BTC": "BTC/USDT",
    "ETH": "ETH/USDT",
    "SOL": "SOL/USDT",
    "BNB": "BNB/USDT",
    "XRP": "XRP/USDT",
}


def _fmt_pct_it(value: float | None) -> str:
    if value is None:
        return "non disponibile"
    sign = "+" if value > 0 else ""
    return f"{sign}{value:,.1f}%".replace(".", ",")


def _fmt_num_it(value: float | None, digits: int = 2) -> str:
    if value is None:
        return "non disponibile"
    return f"{value:,.{digits}f}".replace(".", ",")


def build_explanation(
    row: dict[str, Any],
    news_items: list[dict[str, Any]],
    proposal_text: str,
) -> dict[str, Any]:
    """Three-part explanation. Every claim points to a number or a source."""
    asset = str(row.get("asset") or "?")
    above = bool(row.get("above_ma200"))
    trend = "sopra la media 200" if above else "sotto la media 200"
    days = row.get("days_above_ma200") if above else row.get("days_below_ma200")
    days_text = f" da {int(days)} giorni" if isinstance(days, (int, float)) and days else ""
    vol_band = "non dichiarata"
    vol_value = row.get("volatility_20d_pct")
    if isinstance(vol_value, (int, float)):
        vol_band = "bassa" if vol_value < 15 else "normale" if vol_value <= 40 else "alta"
    scanner_lines = [
        f"punteggio { _fmt_num_it(float(row['score']), 4) if row.get('score') is not None else 'non disponibile' } (posizione nella lista scanner)",
        f"trend: {trend}{days_text}; prezzo {_fmt_num_it(row.get('price'))} contro media 200 {_fmt_num_it(row.get('ma200'))}",
        f"forza 1 mese {_fmt_pct_it(row.get('mom1_pct'))}, 3 mesi {_fmt_pct_it(row.get('mom3_pct'))}, 12 mesi {_fmt_pct_it(row.get('mom12_pct'))}",
        f"volatilità 20 giorni {_fmt_pct_it(vol_value)} ({vol_band}); volume relativo {_fmt_num_it(row.get('relative_volume'), 3)}; distanza dal massimo 52 settimane {_fmt_pct_it(row.get('dist_52w_high_pct'))}; forza contro S&P 500 a 3 mesi {_fmt_pct_it(row.get('rs_vs_sp500_3m_pct'))}",
        f"ultima seduta in cache: {row.get('data_at') or 'non disponibile'}",
    ]
    if row.get("volume_measured") is False:
        scanner_lines.append("volume non misurato per questo asset: il filtro volume non lo ha penalizzato")
    from .agent_news import summarise_news

    news_lines = summarise_news(news_items, asset)
    news_sources = [
        {"source": str(item.get("source") or ""), "title": str(item.get("title") or ""),
         "link": str(item.get("link") or ""), "date": str(item.get("date") or "")}
        for item in news_items
    ]
    from .ai_online import explain_proposal

    online = explain_proposal(
        {"asset": asset, "proposal": proposal_text, "numbers": scanner_lines},
        news_items,
    )
    return {
        "scanner": scanner_lines,
        "news": news_lines,
        "proposal": proposal_text,
        "news_sources": news_sources,
        "news_count": len(news_sources),
        "ai_online": online,
    }


def proposal_sentence(row: dict[str, Any], action_words: str) -> str:
    asset = str(row.get("asset") or "?")
    score = row.get("score")
    score_text = _fmt_num_it(float(score), 4) if score is not None else "non disponibile"
    return (
        f"Propongo di {action_words} {asset} perché è in cima allo scanner "
        f"(punteggio {score_text}) e il motivo calcolato dice: {row.get('reason_text') or 'motivo non disponibile'}. "
        "Servono il volume e la volatilità dichiarati qui sopra; se approvi, l'ordine paper parte solo dopo la tua approvazione."
    )


def count_today(log: ProposalLog, day: str) -> int:
    """Proposals recorded on one UTC day (YYYY-MM-DD), any status."""
    rows = log.rows(limit=500)
    return sum(1 for row in rows if str(row.ts)[:10] == day)


def expire_pending(log: ProposalLog, *, now: datetime) -> int:
    """Mark pending proposals older than AGENT32_EXPIRE_HOURS as expired."""
    changed = 0
    for row in log.pending(limit=200):
        try:
            stamp = datetime.fromisoformat(str(row.ts).replace("Z", "+00:00"))
        except ValueError:
            continue
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=UTC)
        if (now - stamp).total_seconds() > AGENT32_EXPIRE_HOURS * 3600.0:
            log.connection.execute(
                "UPDATE proposals SET status = 'expired', reject_reason = ? WHERE id = ?",
                ("scaduta: oltre 24 ore senza decisione", row.id),
            )
            changed += 1
    if changed:
        log.connection.commit()
    return changed


def make_blocked_proposal(
    row: dict[str, Any] | None,
    *,
    reason: str,
    status: str,
    explanation: dict[str, Any] | None = None,
    stamp: str | None = None,
    blocked_rule: str = "block32_limits",
    checks: list[dict[str, Any]] | None = None,
) -> Proposal:
    asset = str((row or {}).get("asset") or "?")
    pair = PAIR_BY_ASSET.get(asset, asset)
    filters: list[dict[str, Any]] = [
        {"name": blocked_rule, "ok": False, "reason": reason}
    ]
    for item in checks or []:
        if not item.get("ok"):
            filters.append({
                "name": f"antiloss_{item.get('rule')}",
                "ok": False,
                "reason": item.get("reason"),
            })
    return Proposal(
        ts=stamp or now_iso(),
        action="none",
        pair=pair,
        strategy=AGENT32_STRATEGY,
        size_pct=None,
        price=float(row["price"]) if row and row.get("price") is not None else None,
        reason=f"nessuna proposta per {asset}: {reason}",
        consensus=0,
        consensus_needed=0,
        signals={"asset": asset, "explanation": explanation or {}, "blocked": reason},
        filters=filters,
        memory_used=[],
        decision_score={"explanation": explanation or {}, "status": status},
        status=status,
        reject_reason=reason,
        blocked_rule=blocked_rule,
    )


def propose_from_scanner(
    top: int = 3,
    *,
    proposals_path: Path | str = PROPOSALS_DB,
    scan: dict[str, Any] | None = None,
    news_payload: dict[str, Any] | None = None,
    now: datetime | None = None,
    max_per_day: int = AGENT32_MAX_PER_DAY,
    antiloss_config: antiloss.AntiLossConfig | None = None,
    antiloss_state_path: Path | str | None = None,
) -> list[Proposal]:
    """Write proposals for the top scanner assets. Limits stop the rest.

    Rules: stale data blocks the asset; assets removed by the volume
    filter are never proposed; the daily cap stops new proposals once
    reached. Blocked attempts are recorded with their reason.
    """
    from .agent_news import fetch_all, news_for_asset
    from .scanner import load_scan

    stamp = now or datetime.now(UTC)
    day = stamp.date().isoformat()
    payload = scan if scan is not None else load_scan()
    if not payload.get("available"):
        raise ValueError(f"scanner non disponibile: {payload.get('reason')}")
    kept = list(payload.get("kept") or [])
    stale_assets = {str(row.get("asset")) for row in (payload.get("stale") or [])}
    filters = payload.get("filters") or {}
    removed_volume = {str(a) for a in (filters.get("removed_low_volume_assets") or [])}
    news = news_payload if news_payload is not None else fetch_all()
    log = ProposalLog(proposals_path)
    try:
        expire_pending(log, now=stamp)
        created: list[Proposal] = []
        for row in kept[: max(0, int(top))]:
            asset = str(row.get("asset") or "")
            already = count_today(log, day)
            pair = PAIR_BY_ASSET.get(asset, asset)
            if str(row.get("stale")) == "True" or asset in stale_assets:
                proposal = make_blocked_proposal(
                    row, reason="dato vecchio: ultima seduta oltre 3 sedute indietro (regola scanner)",
                    status="blocked_stale", stamp=stamp.isoformat(),
                )
            elif asset in removed_volume:
                proposal = make_blocked_proposal(
                    row,
                    reason="tolto dal filtro volume dello scanner: nessuna proposta",
                    status="blocked_volume",
                    stamp=stamp.isoformat(),
                )
            elif already >= max_per_day:
                proposal = make_blocked_proposal(
                    row,
                    reason=f"tetto giornaliero raggiunto ({already}/{max_per_day}): nessuna nuova proposta oggi",
                    status="blocked_limit",
                    stamp=stamp.isoformat(),
                )
            else:
                items = news_for_asset(asset, news)
                text_action = proposal_sentence(row, "comprare in paper")
                explanation = build_explanation(row, items, text_action)
                # Block 43: the public exchange price wins when a feed answers.
                # When it is down the scanner market price stays, with the reason.
                scanner_price = (float(row["price"])
                                 if row.get("price") is not None else None)
                price = scanner_price
                feed_ctx: dict[str, Any] = {}
                try:
                    from .feeds import chosen_public_quote

                    pub = chosen_public_quote(pair, now=stamp)
                    if pub.get("available"):
                        price = float(pub["price"])
                        feed_ctx = {
                            "feed_id": pub.get("feed_id"),
                            "feed_kind": "broker",
                            "feed_label": pub.get("feed_label"),
                            "feed_exchange": pub.get("exchange"),
                            "feed_read_at": pub.get("read_at"),
                            "feed_source": pub.get("source"),
                            "scanner_price_market": scanner_price,
                            "feed_header": f"{pair} · {pub.get('feed_label')} · letto {pub.get('read_at')}",
                        }
                    else:
                        feed_ctx = {
                            "feed_id": "market:scanner",
                            "feed_kind": "market",
                            "feed_label": "prezzo di mercato · scanner",
                            "fallback_reason": pub.get("reason") or "feed pubblico non disponibile",
                            "scanner_price_market": scanner_price,
                        }
                except Exception as exc:  # noqa: BLE001 - declared, never invented
                    feed_ctx = {
                        "feed_id": "market:scanner",
                        "feed_kind": "market",
                        "feed_label": "prezzo di mercato · scanner",
                        "fallback_reason": f"feed pubblico non letto ({type(exc).__name__})",
                        "scanner_price_market": scanner_price,
                    }
                score = row.get("score")
                score_text = _fmt_num_it(float(score), 4) if score is not None else "n/d"
                al_cfg = antiloss_config if antiloss_config is not None else antiloss.load_config()
                al_state = antiloss.load_state(antiloss_state_path)
                al_feats: dict[str, Any] = {
                    "atr_pct": row.get("atr_pct"),
                    "adx": row.get("adx"),
                    "range_pct": row.get("range_pct"),
                }
                if al_feats["atr_pct"] is None or al_feats["adx"] is None or al_feats["range_pct"] is None:
                    try:
                        from pathlib import Path as _P

                        import pandas as _pd

                        candle_path = _P(
                            antiloss.CANDLES_BY_TIMEFRAME.get(
                                al_cfg.default_horizon, antiloss.CANDLES_1M
                            )
                        )
                        if pair == "BTC/USDT" and candle_path.exists():
                            frame_now = _pd.read_feather(candle_path)
                            al_feats = antiloss.regime_features(frame_now, al_cfg)
                    except Exception:  # noqa: BLE001 - declared as non misurato
                        pass
                al_equity = float(al_cfg.survival_start_balance)
                al_entry = float(price) if price is not None else float(scanner_price or 1.0)
                al_result = antiloss.evaluate_entry(
                    equity=al_equity,
                    entry=al_entry,
                    atr_pct=al_feats.get("atr_pct"),
                    adx=al_feats.get("adx"),
                    range_pct=al_feats.get("range_pct"),
                    now=stamp,
                    state=al_state,
                    cfg=al_cfg,
                    expected_move_pct=al_feats.get("atr_pct"),
                    source=pair,
                )
                antiloss.save_state(al_state, antiloss_state_path)
                if not al_result["allowed"]:
                    proposal = make_blocked_proposal(
                        row,
                        reason=al_result["reason"],
                        status="blocked_risk",
                        explanation=explanation,
                        stamp=stamp.isoformat(),
                        blocked_rule=str(al_result["blocked_by"] or "antiloss"),
                        checks=al_result["checks"],
                    )
                else:
                    al_filters = [
                        {
                            "name": f"antiloss_{item['rule']}",
                            "ok": bool(item["ok"]),
                            "reason": item["reason"],
                        }
                        for item in al_result["checks"]
                    ]
                    al_size_pct = (
                        float(al_result["sizing"]["stake"]) / al_equity
                        if al_equity > 0 else 0.20
                    )
                    proposal = Proposal(
                        ts=stamp.isoformat(),
                        action="open",
                        pair=pair,
                        strategy=AGENT32_STRATEGY,
                        size_pct=max(0.0, min(1.0, al_size_pct)),
                        price=price,
                        reason=f"{asset} in cima allo scanner (punteggio {score_text}): {row.get('reason_text') or ''}",
                        consensus=1,
                        consensus_needed=1,
                        signals={
                            "asset": asset,
                            "score": row.get("score"),
                            "reason_text": row.get("reason_text"),
                            "price": row.get("price"),
                            "data_at": row.get("data_at"),
                            "market": row.get("market"),
                            "news_count": len(items),
                            "explanation": explanation,
                            "antiloss": {
                                "allowed": True,
                                "sizing": al_result["sizing"],
                                "features": {
                                    "atr_pct": al_feats.get("atr_pct"),
                                    "adx": al_feats.get("adx"),
                                    "range_pct": al_feats.get("range_pct"),
                                },
                            },
                            **feed_ctx,
                        },
                        filters=[
                            {
                                "name": "block32_limits",
                                "ok": True,
                                "reason": "dati freschi, filtro volume superato, sotto il tetto giornaliero",
                            },
                            *al_filters,
                        ],
                        memory_used=[],
                        decision_score={"explanation": explanation, "antiloss": al_result},
                        status="pending",
                    )
            log.record(proposal)
            created.append(proposal)
        return created
    finally:
        log.close()


def log_export(path: Path | str = PROPOSALS_DB, limit: int = 500) -> dict[str, Any]:
    """Full decision log as JSON-ready data (Block 32, requirement 4)."""
    log = ProposalLog(path)
    try:
        rows = [row.as_dict() for row in log.rows(limit=limit)]
        return {"available": True, "count": len(rows), "proposals": rows, "summary": log.summary()}
    finally:
        log.close()
