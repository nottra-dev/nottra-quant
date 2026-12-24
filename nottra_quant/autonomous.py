"""Blocco 67: agente autonomo, solo in paper.

L'agente apre e chiude operazioni virtuali senza approvazione di una persona.
Regole di sicurezza, tutte configurabili in ``configs/autonomous.json``:

- **solo paper**: se il modo non e' ``paper`` (``configs/paper.json``) l'agente
  rifiuta ogni azione. Non esiste una strada verso soldi veri: qui non si invia
  mai un ordine, si scrive solo sul conto paper locale;
- **rischio massimo per operazione** (``max_risk_per_trade``, limite 0,5%..2%);
- **massimo numero di posizioni aperte** (``max_positions``, 1..10);
- **perdita massima giornaliera** (``max_daily_loss_pct``, 0,5%..10%): quando la
  perdita del giorno raggiunge il limite, l'agente chiude le posizioni e si ferma;
- **stop e restart** dalla dashboard o da codice: lo stato fermo resta finche' una
  persona non preme "Riavvia";
- **ogni scelta e' spiegata**: azione, mercato, motivo in italiano e numeri usati
  in ``paper/autonomous_decisions.jsonl`` e nella dashboard.

La strategia e' quella scelta con lo studio ``scripts/strategia_block67.py``:
rottura del massimo delle ultime 20 sedute, stop 8%, target 20%.
Nessuna promessa di rendimento. I numeri sono storici e simulati.
"""
from __future__ import annotations

import contextlib
import json
import threading
import time
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from . import mode as mode_mod
from .files import atomic_write_json, atomic_write_text
from .paper_account import PaperAccount

ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = ROOT / "configs" / "autonomous.json"
STATE_PATH = ROOT / "paper" / "autonomous_state.json"
ACCOUNT_PATH = ROOT / "paper" / "autonomous_account.json"
DECISIONS_PATH = ROOT / "paper" / "autonomous_decisions.jsonl"
MODE_CONFIG = ROOT / "configs" / "paper.json"
SCANNER_DIR = ROOT / "user_data" / "scanner51"

MAX_RISK_CAP = 0.02
MIN_RISK_CAP = 0.0005
MAX_POSITIONS_CAP = 10
MAX_DAILY_LOSS_CAP = 0.10
MIN_DAILY_LOSS_CAP = 0.005
ACTIONS = ("start", "stop", "restart", "cycle")
MAX_DECISIONS_KEPT = 250


@dataclass(frozen=True)
class AutonomousConfig:
    paper_only: bool = True
    starting_capital: float = 10_000.0
    fee_rate: float = 0.001
    slippage_level: str = "medium"
    max_risk_per_trade: float = 0.005
    max_positions: int = 3
    max_daily_loss_pct: float = 0.02
    max_stake_pct: float = 0.5
    interval_s: int = 300
    entry_lookback: int = 20
    stop_pct: float = 0.08
    take_profit_pct: float = 0.20
    max_stale_days: int = 7
    strategy_name: str = "donchian20_tp_sl"
    strategy_label: str = "Rottura del massimo delle ultime 20 sedute, stop 8%, target 20%"
    ai_enabled: bool = False
    ai_threshold: float = 0.0
    ai_model_path: str = "paper/ai_model.joblib"
    ai_reason: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def load_config(path: str | Path | None = None) -> AutonomousConfig:
    """Load and validate limits. Values outside the safe range are clamped."""
    target = Path(path) if path is not None else CONFIG_PATH
    raw: dict[str, Any] = {}
    if target.exists():
        try:
            stored = json.loads(target.read_text(encoding="utf-8"))
            if isinstance(stored, dict):
                raw = stored
        except (OSError, ValueError):
            raw = {}
    strat = raw.get("strategy") if isinstance(raw.get("strategy"), dict) else {}
    ai = raw.get("ai_model") if isinstance(raw.get("ai_model"), dict) else {}
    defaults = AutonomousConfig()

    def num(key: str, default: float, lo: float, hi: float) -> float:
        try:
            value = float(raw.get(key, default))
        except (TypeError, ValueError):
            value = default
        if value != value:  # NaN
            value = default
        return min(hi, max(lo, value))

    risk = num("max_risk_per_trade", defaults.max_risk_per_trade, MIN_RISK_CAP, MAX_RISK_CAP)
    max_pos = int(num("max_positions", defaults.max_positions, 1, MAX_POSITIONS_CAP))
    daily = num("max_daily_loss_pct", defaults.max_daily_loss_pct, MIN_DAILY_LOSS_CAP, MAX_DAILY_LOSS_CAP)
    stake = num("max_stake_pct", defaults.max_stake_pct, 0.01, 1.0)
    fee = num("fee_rate", defaults.fee_rate, 0.0, 0.01)
    interval = int(num("interval_s", defaults.interval_s, 30, 86_400))
    lookback = int(num("entry_lookback", defaults.entry_lookback, 5, 200))
    stop = num("stop_pct", defaults.stop_pct, 0.005, 0.5)
    take = num("take_profit_pct", defaults.take_profit_pct, 0.005, 2.0)
    stale = int(num("max_stale_days", defaults.max_stale_days, 1, 30))
    slip = str(raw.get("slippage_level", defaults.slippage_level))
    if slip not in ("low", "medium", "high"):
        slip = "medium"
    paper_only = bool(raw.get("paper_only", True))
    ai_thr = float(ai.get("threshold", defaults.ai_threshold)) if ai else defaults.ai_threshold
    if ai_thr != ai_thr:
        ai_thr = defaults.ai_threshold
    ai_thr = min(1.0, max(-1.0, ai_thr))
    ai_path = str(ai.get("path") or defaults.ai_model_path)
    return AutonomousConfig(
        paper_only=paper_only,
        starting_capital=float(raw.get("starting_capital", defaults.starting_capital) or defaults.starting_capital),
        fee_rate=fee,
        slippage_level=slip,
        max_risk_per_trade=risk,
        max_positions=max_pos,
        max_daily_loss_pct=daily,
        max_stake_pct=stake,
        interval_s=interval,
        entry_lookback=lookback,
        stop_pct=stop,
        take_profit_pct=take,
        max_stale_days=stale,
        strategy_name=str(strat.get("name") or defaults.strategy_name),
        strategy_label=str(strat.get("label") or defaults.strategy_label),
        ai_enabled=bool(ai.get("enabled", defaults.ai_enabled)),
        ai_threshold=ai_thr,
        ai_model_path=ai_path,
        ai_reason=str(ai.get("reason") or defaults.ai_reason),
    )


def _now(ts: str | None = None) -> str:
    if ts:
        return str(ts)
    return datetime.now(UTC).isoformat()


def _default_state() -> dict[str, Any]:
    return {
        "enabled": False,
        "stopped": False,
        "halt_reason": None,
        "halt_at": None,
        "day": None,
        "day_start_equity": None,
        "cycles": 0,
        "last_cycle_at": None,
        "last_cycle_action": None,
        "decisions": [],
    }


def load_state(path: str | Path | None = None) -> dict[str, Any]:
    target = Path(path) if path is not None else STATE_PATH
    state = _default_state()
    if target.exists():
        try:
            raw = json.loads(target.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                for key in state:
                    if key in raw:
                        state[key] = raw[key]
        except (OSError, ValueError):
            pass
    if not isinstance(state.get("decisions"), list):
        state["decisions"] = []
    return state


def save_state(state: dict[str, Any], path: str | Path | None = None) -> None:
    target = Path(path) if path is not None else STATE_PATH
    atomic_write_json(target, state)


def _append_decision(
    state: dict[str, Any],
    decisions_path: Path,
    *,
    ts: str,
    action: str,
    pair: str,
    reason: str,
    numbers: dict[str, Any] | None = None,
) -> dict[str, Any]:
    record = {
        "ts": ts,
        "action": action,
        "pair": pair,
        "reason": reason,
        "numbers": numbers or {},
        "paper_only": True,
    }
    state.setdefault("decisions", []).append(record)
    state["decisions"] = state["decisions"][-MAX_DECISIONS_KEPT:]
    with contextlib.suppress(OSError):
        decisions_path.parent.mkdir(parents=True, exist_ok=True)
        with decisions_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    return record


def consensus_decision(
    rule_buy: bool,
    model_score: float | None,
    threshold: float,
    *,
    enabled: bool,
) -> tuple[str, str, str]:
    """Blocco 68: decide se aprire con la regola e il modello AI (consenso).

    Ritorna (azione, motivo, chi_ha_pesato). ``chi_ha_pesato`` vale
    "regole", "modello AI", "regole e modello" o "nessuno".
    """
    if not enabled:
        if rule_buy:
            return "buy", "modello AI spento (nessun consenso richiesto): decide la regola", "regole"
        return "hold", "modello AI spento (nessun consenso richiesto): decide la regola", "regole"
    if model_score is None:
        return ("hold", "modello AI non disponibile: nessuna apertura", "nessuno")
    model_ok = model_score > threshold
    if rule_buy and model_ok:
        return ("buy",
                f"regole e modello AI d'accordo (punteggio {model_score:.4f} > soglia {threshold:.4f})",
                "regole e modello")
    if rule_buy and not model_ok:
        return ("hold",
                f"regola favorevole ma modello AI contrario (punteggio {model_score:.4f} <= soglia {threshold:.4f})",
                "modello AI")
    if not rule_buy and model_ok:
        return ("hold",
                f"modello AI favorevole (punteggio {model_score:.4f} > soglia {threshold:.4f}) ma la regola non da' segnale",
                "regole")
    return ("hold",
            f"nessun consenso: regola senza rottura, modello AI {model_score:.4f} <= soglia {threshold:.4f}",
            "regole e modello")


def live_block_reason(mode_config_path: str | Path | None = None, *, paper_only: bool = True) -> str | None:
    """Return a plain reason when the agent must refuse. None means paper OK."""
    mode_path = Path(mode_config_path) if mode_config_path is not None else MODE_CONFIG
    current = mode_mod.mode_state(config_path=mode_path).mode
    if current != "paper":
        return (
            f"modalita {current}: l'agente autonomo esiste solo in paper, "
            "nessun ordine vero e nessuna strada verso soldi veri"
        )
    if not paper_only:
        return "config autonomous: paper_only deve restare true; l'agente autonomo esiste solo in paper"
    return None


class AutonomousAgent:
    """State machine of the autonomous paper agent. Never sends a real order."""

    def __init__(
        self,
        *,
        config_path: str | Path | None = None,
        state_path: str | Path | None = None,
        account_path: str | Path | None = None,
        decisions_path: str | Path | None = None,
        mode_config_path: str | Path | None = None,
        account: PaperAccount | None = None,
        config: AutonomousConfig | None = None,
    ):
        self.config_path = Path(config_path) if config_path is not None else CONFIG_PATH
        self.state_path = Path(state_path) if state_path is not None else STATE_PATH
        self.account_path = Path(account_path) if account_path is not None else ACCOUNT_PATH
        self.decisions_path = Path(decisions_path) if decisions_path is not None else DECISIONS_PATH
        self.mode_config_path = Path(mode_config_path) if mode_config_path is not None else MODE_CONFIG
        self.cfg = config or load_config(self.config_path)
        self.state = load_state(self.state_path)
        self.account = account or PaperAccount(self.account_path)
        if not self.account_path.exists():
            self.account.state.cash = float(self.cfg.starting_capital)
        self._apply_limits()

    def _apply_limits(self) -> None:
        st = self.account.state
        st.risk_per_trade = float(self.cfg.max_risk_per_trade)
        st.max_positions = int(self.cfg.max_positions)
        st.fee_rate = float(self.cfg.fee_rate)
        st.slippage_level = str(self.cfg.slippage_level)

    def blocker(self) -> str | None:
        return live_block_reason(self.mode_config_path, paper_only=self.cfg.paper_only)

    def _save(self) -> None:
        save_state(self.state, self.state_path)

    def _record(self, ts: str, action: str, pair: str, reason: str,
                numbers: dict[str, Any] | None = None) -> dict[str, Any]:
        rec = _append_decision(self.state, self.decisions_path, ts=ts, action=action,
                               pair=pair, reason=reason, numbers=numbers)
        self._save()
        return rec

    # ---- controls (dashboard buttons call these) ----

    def start(self, ts: str | None = None) -> dict[str, Any]:
        stamp = _now(ts)
        blocked = self.blocker()
        if blocked:
            return {"ok": False, "reason": blocked, "blocked": True, "status": self.status()}
        if self.state.get("stopped"):
            return {"ok": False, "reason": "agente fermo: premi Riavvia per ripartire",
                    "status": self.status()}
        if not self.state.get("enabled"):
            self.state["enabled"] = True
            self._record(stamp, "avvio", "-",
                         "agente autonomo avviato in paper: apre e chiude da solo con i limiti di sicurezza")
        return {"ok": True, "reason": "agente autonomo avviato in paper", "status": self.status()}

    def stop(self, reason: str = "fermato da una persona", ts: str | None = None) -> dict[str, Any]:
        stamp = _now(ts)
        self.state["enabled"] = False
        self.state["stopped"] = True
        self.state["halt_reason"] = reason
        self.state["halt_at"] = stamp
        self.account.stop()
        self._record(stamp, "fermo", "-", reason,
                     {"posizioni_aperte": len(self.account.state.positions)})
        return {"ok": True, "reason": reason, "status": self.status()}

    def restart(self, ts: str | None = None) -> dict[str, Any]:
        stamp = _now(ts)
        blocked = self.blocker()
        if blocked:
            return {"ok": False, "reason": blocked, "blocked": True, "status": self.status()}
        self.state["stopped"] = False
        self.state["halt_reason"] = None
        self.state["halt_at"] = None
        self.state["enabled"] = True
        self.state["day"] = None
        self.state["day_start_equity"] = None
        self.account.restart()
        self._apply_limits()
        self._record(stamp, "riavvio", "-",
                     "agente riavviato in paper: fermo azzerato, il limite di perdita giornaliera riparte dal patrimonio di adesso")
        return {"ok": True, "reason": "agente riavviato in paper", "status": self.status()}

    # ---- cycle ----

    def cycle(
        self,
        signals: dict[str, dict[str, Any]] | None = None,
        prices: dict[str, float] | None = None,
        ts: str | None = None,
    ) -> dict[str, Any]:
        """One autonomous step: exits, stops, targets, entries. Paper only."""
        stamp = _now(ts)
        signals = signals or {}
        prices = {str(k): float(v) for k, v in (prices or {}).items() if v and float(v) > 0}
        blocked = self.blocker()
        if blocked:
            last = (self.state.get("decisions") or [None])[-1]
            if not last or last.get("action") != "bloccato" or last.get("reason") != blocked:
                self._record(stamp, "bloccato", "-", blocked)
                self.state["last_cycle_action"] = "bloccato"
                self._save()
            return {"ok": False, "ran": False, "reason": blocked, "blocked": True,
                    "actions": [], "status": self.status()}
        if self.state.get("stopped"):
            self.state["last_cycle_action"] = "fermo"
            return {"ok": True, "ran": False, "reason": self.state.get("halt_reason") or "fermo",
                    "actions": [], "status": self.status()}
        if not self.state.get("enabled"):
            return {"ok": True, "ran": False, "reason": "agente spento", "actions": [],
                    "status": self.status()}
        self._apply_limits()
        actions: list[dict[str, Any]] = []
        # mark prices for positions without a fresh price
        for pos in self.account.state.positions:
            prices.setdefault(pos.pair, pos.entry_price)
        equity_now = self.account.equity(prices)
        day = stamp[:10]
        if self.state.get("day") != day or self.state.get("day_start_equity") is None:
            self.state["day"] = day
            self.state["day_start_equity"] = equity_now
        day_start = float(self.state["day_start_equity"])
        self.state["cycles"] = int(self.state.get("cycles") or 0) + 1
        self.state["last_cycle_at"] = stamp

        # 1) daily loss limit: close everything and stop
        if day_start > 0:
            loss_pct = (equity_now / day_start - 1.0) * 100.0
            limit_pct = float(self.cfg.max_daily_loss_pct) * 100.0
            if loss_pct <= -limit_pct:
                for pos in list(self.account.state.positions):
                    px = prices.get(pos.pair, pos.entry_price)
                    trade = self.account.close_position(
                        pos.pair, px, stamp, "daily_loss_stop")
                    if trade:
                        rec = {"ts": stamp, "action": "chiudi", "pair": pos.pair,
                               "reason": f"perdita giornaliera massima: chiudo al prezzo {px:.4f}",
                               "pnl": round(trade.pnl, 2)}
                        actions.append(rec)
                reason = (
                    f"perdita giornaliera {loss_pct:.2f}% oltre il limite -{limit_pct:.2f}%: "
                    "tutto fermo, serve Riavvia"
                )
                self.state["enabled"] = False
                self.state["stopped"] = True
                self.state["halt_reason"] = reason
                self.state["halt_at"] = stamp
                self.account.stop()
                self.state["last_cycle_action"] = "fermo"
                self._record(stamp, "fermo", "-", reason, {
                    "patrimonio": round(equity_now, 2),
                    "patrimonio_inizio_giorno": round(day_start, 2),
                    "perdita_giorno_pct": round(loss_pct, 2),
                    "limite_pct": round(limit_pct, 2),
                })
                self._save()
                return {"ok": True, "ran": True, "actions": actions, "halted": True,
                        "reason": reason, "status": self.status()}

        # 2) stop and target already configured on each position
        for trade in self.account.check_stops(prices, stamp):
            rec = {"ts": stamp, "action": "chiudi", "pair": trade.pair,
                   "reason": f"{'stop' if trade.exit_reason == 'stop' else 'target'} raggiunto: "
                             f"chiusa a {trade.exit_price:.4f}, risultato {trade.pnl:+.2f} USD paper",
                   "pnl": round(trade.pnl, 2)}
            actions.append(rec)
            self._record(stamp, "chiudi", trade.pair, rec["reason"],
                         {"prezzo": round(trade.exit_price, 4), "pnl_usd": round(trade.pnl, 2),
                          "motivo_uscita": trade.exit_reason})

        # 3) exit signals
        for pos in list(self.account.state.positions):
            sig = signals.get(pos.pair) or {}
            if str(sig.get("action")) == "exit":
                px = prices.get(pos.pair, pos.entry_price)
                trade = self.account.close_position(pos.pair, px, stamp, "signal")
                if trade:
                    reason = f"segnale di uscita: {sig.get('reason') or 'condizione non piu valida'}"
                    actions.append({"ts": stamp, "action": "chiudi", "pair": pos.pair,
                                    "reason": reason, "pnl": round(trade.pnl, 2)})
                    self._record(stamp, "chiudi", pos.pair, reason,
                                 {"prezzo": round(px, 4), "pnl_usd": round(trade.pnl, 2)})

        # 4) entries
        held = {p.pair for p in self.account.state.positions}
        for pair in sorted(signals):
            sig = signals.get(pair) or {}
            if str(sig.get("action")) != "buy":
                continue
            if pair in held:
                continue
            if len(self.account.state.positions) >= int(self.cfg.max_positions):
                reason = (f"segnale su {pair} ignorato: gia' {len(self.account.state.positions)} "
                          f"posizioni aperte (massimo {self.cfg.max_positions})")
                actions.append({"ts": stamp, "action": "nessuna azione", "pair": pair, "reason": reason})
                self._record(stamp, "nessuna azione", pair, reason)
                continue
            px = prices.get(pair)
            if not px or px <= 0:
                continue
            stop = px * (1.0 - float(self.cfg.stop_pct))
            take = px * (1.0 + float(self.cfg.take_profit_pct))
            ok = self.account.open_position(pair, px, stamp, stop_price=stop,
                                            take_price=take, tag=f"autonomo:{self.cfg.strategy_name}")
            if ok:
                pos = next(p for p in self.account.state.positions if p.pair == pair)
                stake = pos.stake
                stake_cap = equity_now * float(self.cfg.max_stake_pct)
                if stake > stake_cap and equity_now > 0:
                    # cap the stake: reduce amount so the position stays inside max_stake_pct
                    excess = stake - stake_cap
                    reduce = min(pos.amount, excess / pos.entry_price)
                    if reduce > 0:
                        pos.amount -= reduce
                        pos.stake -= reduce * pos.entry_price
                        with contextlib.suppress(Exception):
                            self.account.state.cash += reduce * pos.entry_price
                        self.account.save()
                reason = (
                    f"acquisto su {pair} a {px:.4f}: {sig.get('reason') or 'rottura del massimo'}; "
                    f"stop {stop:.4f} (-{self.cfg.stop_pct * 100:.0f}%), target {take:.4f} "
                    f"(+{self.cfg.take_profit_pct * 100:.0f}%), rischio {self.cfg.max_risk_per_trade * 100:.2f}% "
                    f"del patrimonio paper"
                )
                actions.append({"ts": stamp, "action": "apri", "pair": pair, "reason": reason})
                self._record(stamp, "apri", pair, reason, {
                    "prezzo": round(px, 4), "stop": round(stop, 4), "target": round(take, 4),
                    "stake_usd": round(pos.stake, 2),
                    "rischio_usd": round(equity_now * self.cfg.max_risk_per_trade, 2),
                    **(sig.get("numbers") or {}),
                })
                held.add(pair)
            else:
                reason = f"segnale su {pair} non eseguito: conto paper in pausa o fondi insufficienti"
                actions.append({"ts": stamp, "action": "nessuna azione", "pair": pair, "reason": reason})
                self._record(stamp, "nessuna azione", pair, reason)

        # 5) cycle summary
        if not actions:
            buys = sum(1 for s in signals.values() if s.get("action") == "buy")
            exits = sum(1 for s in signals.values() if s.get("action") == "exit")
            reason = (
                f"nessuna operazione: {len(self.account.state.positions)} posizioni aperte, "
                f"{buys} segnali di acquisto, {exits} segnali di uscita"
            )
            self._record(stamp, "nessuna azione", "-", reason,
                         {"posizioni": len(self.account.state.positions), "equity": round(equity_now, 2)})
        self.state["last_cycle_action"] = actions[0]["action"] if actions else "nessuna azione"
        self._save()
        return {"ok": True, "ran": True, "actions": actions, "halted": False,
                "reason": None, "status": self.status()}

    def cycle_from_cache(self, ts: str | None = None, cache_dir: str | Path | None = None) -> dict[str, Any]:
        """Build signals from the cached daily candles and run one cycle."""
        stamp = _now(ts)
        blocked = self.blocker()
        if blocked:
            return self.cycle({}, {}, stamp)
        if self.state.get("stopped") or not self.state.get("enabled"):
            return {"ok": True, "ran": False,
                    "reason": self.state.get("halt_reason") or "agente spento",
                    "actions": [], "status": self.status()}
        signals, prices = daily_signals(cache_dir, self.cfg)
        for pos in self.account.state.positions:
            if pos.pair not in prices:
                prices[pos.pair] = pos.entry_price
        return self.cycle(signals, prices, stamp)

    # ---- read-only status ----

    def status(self, prices: dict[str, float] | None = None) -> dict[str, Any]:
        prices = prices or {}
        acct = self.account
        for pos in acct.state.positions:
            prices.setdefault(pos.pair, pos.entry_price)
        equity = acct.equity(prices)
        day_start = self.state.get("day_start_equity")
        day_loss = None
        if day_start and float(day_start) > 0:
            day_loss = round((equity / float(day_start) - 1.0) * 100.0, 2)
        trades = acct.state.trades
        wins = sum(1 for t in trades if t.pnl > 0)
        realized = round(sum(t.pnl for t in trades), 2)
        blocker = self.blocker()
        if blocker:
            state_label = "Bloccato"
        elif self.state.get("stopped"):
            state_label = "Fermo"
        elif self.state.get("enabled"):
            state_label = "Attivo"
        else:
            state_label = "Spento"
        return {
            "paper_only": True,
            "mode_blocked": blocker,
            "state": state_label,
            "enabled": bool(self.state.get("enabled")),
            "stopped": bool(self.state.get("stopped")),
            "halt_reason": self.state.get("halt_reason"),
            "halt_at": self.state.get("halt_at"),
            "cycles": int(self.state.get("cycles") or 0),
            "last_cycle_at": self.state.get("last_cycle_at"),
            "last_cycle_action": self.state.get("last_cycle_action"),
            "day": self.state.get("day"),
            "day_start_equity": day_start,
            "day_loss_pct": day_loss,
            "limits": {
                "max_risk_per_trade": self.cfg.max_risk_per_trade,
                "max_positions": self.cfg.max_positions,
                "max_daily_loss_pct": self.cfg.max_daily_loss_pct,
                "max_stake_pct": self.cfg.max_stake_pct,
                "fee_rate": self.cfg.fee_rate,
                "slippage_level": self.cfg.slippage_level,
            },
            "strategy": {
                "name": self.cfg.strategy_name,
                "label": self.cfg.strategy_label,
                "entry_lookback": self.cfg.entry_lookback,
                "stop_pct": self.cfg.stop_pct,
                "take_profit_pct": self.cfg.take_profit_pct,
            },
            "ai_model": _ai_status(self.cfg),
            "account": {
                "starting_capital": self.cfg.starting_capital,
                "cash": round(acct.state.cash, 2),
                "equity": round(equity, 2),
                "positions": [asdict(p) for p in acct.state.positions],
                "trades_count": len(trades),
                "wins": wins,
                "win_rate": round(wins / len(trades) * 100.0, 2) if trades else 0.0,
                "realized_pnl_usd": realized,
                "trades": [asdict(t) for t in trades[-100:]],
            },
            "decisions": list(self.state.get("decisions") or [])[-40:],
            "read_at": stamp_now(),
        }


def stamp_now() -> str:
    return datetime.now(UTC).isoformat()


def _ai_status(cfg: AutonomousConfig) -> dict[str, Any]:
    target = Path(cfg.ai_model_path)
    if not target.is_absolute():
        target = ROOT / target
    available = target.exists()
    return {
        "enabled": bool(cfg.ai_enabled),
        "available": bool(available),
        "threshold": float(cfg.ai_threshold),
        "path": cfg.ai_model_path,
        "reason": cfg.ai_reason,
        "note": (
            "modello AI attivo: apre solo con il consenso di regole e modello"
            if cfg.ai_enabled else
            "modello AI spento di default: non batte le regole dentro campione (Blocco 68)"
        ),
    }


def daily_signals(
    cache_dir: str | Path | None = None,
    cfg: AutonomousConfig | None = None,
) -> tuple[dict[str, dict[str, Any]], dict[str, float]]:
    """Buy signals and last prices from the cached daily candles (scanner51 CSV).

    Strategy: close at or above the highest high of the previous ``entry_lookback``
    sessions. Exit is handled by the stop and target stored on the position.
    No signal when the last candle is older than ``max_stale_days``.
    """
    config = cfg or load_config()
    base = Path(cache_dir) if cache_dir is not None else SCANNER_DIR
    lookback = int(config.entry_lookback)
    signals: dict[str, dict[str, Any]] = {}
    prices: dict[str, float] = {}
    if not base.exists():
        return signals, prices
    today = datetime.now(UTC).date()
    ai_payload: dict[str, Any] | None = None
    if config.ai_enabled:
        from . import ai_model as ai_model_mod

        model_target = Path(config.ai_model_path)
        if not model_target.is_absolute():
            model_target = ROOT / model_target
        ai_payload = ai_model_mod.load_model(model_target)
    for path in sorted(base.glob("*.csv")):
        symbol = path.stem
        try:
            df = pd.read_csv(path)
            df["d"] = df["date"].astype(str).str[:10]
            df = df.drop_duplicates("d").sort_values("d").reset_index(drop=True)
        except (OSError, ValueError, KeyError):
            continue
        if len(df) < lookback + 2:
            continue
        try:
            high = df["high"].astype(float)
            close = df["close"].astype(float)
        except (ValueError, KeyError):
            continue
        last_close = float(close.iloc[-1])
        if last_close <= 0:
            continue
        prices[symbol] = last_close
        prior_high = float(high.iloc[-1 - lookback:-1].max())
        last_date = str(df["d"].iloc[-1])[:10]
        stale = False
        with contextlib.suppress(ValueError):
            last_dt = datetime.fromisoformat(last_date).date()
            stale = (today - last_dt).days > int(config.max_stale_days)
        if stale:
            signals[symbol] = {
                "action": "hold",
                "reason": f"dato fermo: ultima candela {last_date}, oltre {config.max_stale_days} giorni",
                "numbers": {"ultima_candela": last_date},
            }
            continue
        broke = last_close >= prior_high
        rule_reason = (
            f"ultima chiusura {last_close:.4f} "
            f"{'>=' if broke else '<'} massimo delle {lookback} sedute precedenti {prior_high:.4f}"
        )
        model_score: float | None = None
        if ai_payload is not None:
            from . import ai_model as ai_model_mod

            model_score = ai_model_mod.score_latest(df, ai_payload["model"])
        action, cons_reason, weighed = consensus_decision(
            broke, model_score, float(config.ai_threshold), enabled=bool(config.ai_enabled),
        )
        numbers: dict[str, Any] = {
            "prezzo": round(last_close, 4),
            "massimo_precedente": round(prior_high, 4),
            "data": last_date,
            "pesato": weighed,
            "modello_ai": (
                "spento" if not config.ai_enabled
                else ("non disponibile" if model_score is None else round(float(model_score), 6))
            ),
        }
        signals[symbol] = {
            "action": action,
            "reason": f"{rule_reason}; {cons_reason}",
            "numbers": numbers,
        }
    return signals, prices


def status() -> dict[str, Any]:
    """Status using the module paths (dashboard and CLI read this)."""
    return AutonomousAgent().status()


def act(action: str, ts: str | None = None) -> dict[str, Any]:
    """Dashboard action: start, stop, restart, cycle. Paper only."""
    if action not in ACTIONS:
        return {"ok": False, "reason": f"azione sconosciuta: {action}"}
    agent = AutonomousAgent()
    if action == "start":
        return agent.start(ts)
    if action == "stop":
        return agent.stop(ts=ts)
    if action == "restart":
        return agent.restart(ts)
    return agent.cycle_from_cache(ts)


def run_loop(stop_event: threading.Event, agent_factory: Any = None, *, tick_s: float = 20.0) -> None:
    """Background loop for the dashboard server. Does nothing while disabled."""
    last_run = 0.0
    while not stop_event.is_set():
        try:
            agent = agent_factory() if agent_factory else AutonomousAgent()
            interval = max(30, int(agent.cfg.interval_s))
            if (agent.state.get("enabled") and not agent.state.get("stopped")
                    and not agent.blocker() and time.monotonic() - last_run >= interval):
                last_run = time.monotonic()
                agent.cycle_from_cache()
        except Exception:  # noqa: BLE001 - loop must never kill the dashboard
            pass
        stop_event.wait(tick_s)


def start_background_loop(interval_tick_s: float = 20.0) -> threading.Event:
    stop_event = threading.Event()
    thread = threading.Thread(target=run_loop, args=(stop_event,), kwargs={"tick_s": interval_tick_s},
                              name="autonomous-paper-agent", daemon=True)
    thread.start()
    return stop_event


def reset_for_tests() -> None:  # pragma: no cover - small helper for manual checks
    with contextlib.suppress(OSError):
        atomic_write_text(DECISIONS_PATH, "")
