"""Historical market events, measured on the downloaded daily candles.

The catalogue is fixed here, with a public source for each event. The numbers
are never typed in: for every event the module measures on the daily candles
already downloaded (``BTC_USD-1d.feather``, Coinbase USD, a wider history
than the USDT study pairs):

- ``max_drawdown_pct``: worst close-to-close fall from the close of the event
  day to the lowest close in the following 180 days;
- ``days_to_trough``: days from the event day to that lowest close;
- ``days_to_recovery``: days until a close first returns to the event-day
  close (``non misurato`` when it never happens inside the data window);
- ``volatility_before_pct`` / ``volatility_after_pct``: stdev of daily log
  returns over the 30 days before and after the event day, in percent.

When the candles do not cover an event, every field is ``non misurato`` with
the reason. Nothing is guessed.

Link to the regime (Block 6, point 6): an event is ``extreme`` when its
measured drawdown is at most -30% or its measured after-volatility is at
least 4% a day. :func:`event_exposure_factor` returns 0.5 for 30 days after
an extreme event and 1.0 otherwise; the walk-forward measurement reports
what that would have done, and the paper guard can read the same factor.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from .data import load_cached_ohlcv
from .files import atomic_write_json, atomic_write_text

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "reports"
EVENTS_JSON = REPORTS / "market_events.json"
EVENTS_MD = REPORTS / "market-events.md"
DAILY_PAIR = "BTC/USD"
DAILY_TIMEFRAME = "1d"
FORWARD_DAYS = 180
RECOVERY_DAYS = 3650
VOL_WINDOW = 30
EXTREME_DRAWDOWN_PCT = -30.0
EXTREME_VOL_PCT = 4.0
EXTREME_WINDOW_DAYS = 30
EXTREME_STAKE_FACTOR = 0.5
NON_MISURATO = "non misurato"


@dataclass(frozen=True)
class MarketEvent:
    name: str
    date: str
    kind: str  # crash | hack | regolatore | halving | macro
    source: str
    pair: str = DAILY_PAIR

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


EVENTS: tuple[MarketEvent, ...] = (
    MarketEvent(
        "COVID crash (Black Thursday)",
        "2020-03-12",
        "macro",
        "https://www.coindesk.com/markets/2020/03/12/down-26-bitcoin-sees-worst-sell-off-in-7-years-as-coronavirus-spurs-flight-to-safety",
    ),
    MarketEvent(
        "Terra/LUNA collapse",
        "2022-05-09",
        "crash",
        "https://en.wikipedia.org/wiki/Terra_(blockchain)",
    ),
    MarketEvent(
        "FTX collapse",
        "2022-11-08",
        "crash",
        "https://en.wikipedia.org/wiki/Bankruptcy_of_FTX",
    ),
    MarketEvent(
        "SEC approves spot Bitcoin ETFs",
        "2024-01-10",
        "regolatore",
        "https://www.sec.gov/newsroom/speeches-statements/gensler-statement-spot-bitcoin-011023",
    ),
    MarketEvent(
        "Bitcoin halving (block 840,000)",
        "2024-04-20",
        "halving",
        "https://bitcoin.org/en/halving",
    ),
)


def _daily_frame(data_dir: Path | None = None) -> pd.DataFrame:
    base = Path(data_dir) if data_dir is not None else ROOT / "user_data" / "data" / "coinbase"
    path = base / f"{DAILY_PAIR.replace('/', '_')}-{DAILY_TIMEFRAME}.feather"
    if not path.exists():
        return pd.DataFrame(columns=["date", "open", "high", "low", "close", "volume"])
    frame = load_cached_ohlcv(path).sort_values("date").reset_index(drop=True)
    return frame


def _volatility(closes: pd.Series) -> float | None:
    if len(closes) < 3:
        return None
    returns = closes.pct_change().dropna()
    if len(returns) < 2:
        return None
    values = [math.log1p(float(r)) for r in returns if float(r) > -1.0]
    if len(values) < 2:
        return None
    mean = sum(values) / len(values)
    var = sum((v - mean) ** 2 for v in values) / (len(values) - 1)
    return round(math.sqrt(var) * 100.0, 4)


def measure_event(event: MarketEvent, frame: pd.DataFrame) -> dict[str, Any]:
    base = {
        **event.as_dict(),
        "max_drawdown_pct": NON_MISURATO,
        "days_to_trough": NON_MISURATO,
        "trough_date": None,
        "days_to_recovery": NON_MISURATO,
        "recovery_date": None,
        "volatility_before_pct": NON_MISURATO,
        "volatility_after_pct": NON_MISURATO,
        "measured": False,
        "reason": None,
    }
    if len(frame) == 0:
        base["reason"] = "no daily candles downloaded"
        return base
    day = pd.Timestamp(event.date, tz="UTC")
    after = frame[frame["date"] >= day]
    if len(after) == 0:
        base["reason"] = f"daily candles end before {event.date}"
        return base
    start_idx = int(after.index[0])
    event_close = float(frame["close"].iloc[start_idx])
    if event_close <= 0:
        base["reason"] = "event-day close is not positive"
        return base
    forward = frame.iloc[start_idx : start_idx + FORWARD_DAYS + 1]
    trough_idx = int(forward["close"].idxmin())
    trough_close = float(frame["close"].loc[trough_idx])
    base["max_drawdown_pct"] = round((trough_close / event_close - 1.0) * 100.0, 4)
    base["days_to_trough"] = int(trough_idx - start_idx)
    base["trough_date"] = str(frame["date"].loc[trough_idx])[:10]
    recovery: int | None = None
    for idx in range(start_idx + 1, min(len(frame), start_idx + RECOVERY_DAYS + 1)):
        if float(frame["close"].iloc[idx]) >= event_close:
            recovery = idx
            break
    if recovery is not None:
        base["days_to_recovery"] = int(recovery - start_idx)
        base["recovery_date"] = str(frame["date"].iloc[recovery])[:10]
    else:
        base["reason"] = "price never returned to the event-day close inside the data"
    before = frame.iloc[max(0, start_idx - VOL_WINDOW) : start_idx]
    after30 = frame.iloc[start_idx : start_idx + VOL_WINDOW]
    vol_before = _volatility(before["close"])
    vol_after = _volatility(after30["close"])
    if vol_before is not None:
        base["volatility_before_pct"] = vol_before
    if vol_after is not None:
        base["volatility_after_pct"] = vol_after
    base["event_close"] = event_close
    base["measured"] = True
    return base


def is_extreme(measured: dict[str, Any]) -> bool:
    drawdown = measured.get("max_drawdown_pct")
    vol = measured.get("volatility_after_pct")
    if isinstance(drawdown, (int, float)) and drawdown <= EXTREME_DRAWDOWN_PCT:
        return True
    return isinstance(vol, (int, float)) and vol >= EXTREME_VOL_PCT


def event_exposure_factor(
    day: Any, measured_events: list[dict[str, Any]]
) -> float:
    """0.5 in the 30 days after an extreme event, else 1.0. Trailing only."""
    stamp = pd.Timestamp(day)
    if stamp.tzinfo is None:
        stamp = stamp.tz_localize("UTC")
    for measured in measured_events:
        if not is_extreme(measured):
            continue
        start = pd.Timestamp(measured["date"], tz="UTC")
        delta = (stamp - start).days
        if 0 <= delta <= EXTREME_WINDOW_DAYS:
            return EXTREME_STAKE_FACTOR
    return 1.0


def measure_all(data_dir: Path | None = None) -> dict[str, Any]:
    frame = _daily_frame(data_dir)
    rows = [measure_event(event, frame) for event in EVENTS]
    payload = {
        "generated_at": datetime.now(UTC).isoformat(),
        "pair": DAILY_PAIR,
        "timeframe": DAILY_TIMEFRAME,
        "candles": int(len(frame)),
        "first_candle": str(frame["date"].iloc[0]) if len(frame) else None,
        "last_candle": str(frame["date"].iloc[-1]) if len(frame) else None,
        "forward_days_for_trough": FORWARD_DAYS,
        "volatility_window_days": VOL_WINDOW,
        "extreme_rule": (
            f"max drawdown <= {EXTREME_DRAWDOWN_PCT}% or 30d-after volatility "
            f">= {EXTREME_VOL_PCT}%/day; exposure x{EXTREME_STAKE_FACTOR} for "
            f"{EXTREME_WINDOW_DAYS} days after an extreme event"
        ),
        "events": rows,
    }
    return payload


def render_markdown(payload: dict[str, Any]) -> str:
    lines = [
        "# Market events: what happened, measured on the downloaded candles",
        "",
        f"- pair: {payload['pair']} {payload['timeframe']} (Coinbase, public candles)",
        f"- candles: {payload['candles']} from {payload['first_candle']} to {payload['last_candle']}",
        f"- generated: {payload['generated_at']}",
        f"- extreme rule: {payload['extreme_rule']}",
        "",
        "| Event | Date | Type | Source | Max fall | Days to trough | "
        "Days to recovery | Volatility 30d before | Volatility 30d after | Extreme |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for row in payload["events"]:
        lines.append(
            f"| {row['name']} | {row['date']} | {row['kind']} | {row['source']} | "
            f"{row['max_drawdown_pct']} | {row['days_to_trough']} | "
            f"{row['days_to_recovery']} | {row['volatility_before_pct']} | "
            f"{row['volatility_after_pct']} | "
            f"{'yes' if is_extreme(row) else 'no'} |"
        )
    lines.append("")
    lines.append(
        "Measured means computed from the daily candles above. "
        "`non misurato` means the candles do not cover the measurement. "
        "The trough is looked for in the 180 days after the event day; "
        "recovery means a close back at or above the event-day close."
    )
    lines.append("")
    return "\n".join(lines)


def write_events(data_dir: Path | None = None) -> dict[str, Any]:
    payload = measure_all(data_dir)
    REPORTS.mkdir(parents=True, exist_ok=True)
    atomic_write_json(EVENTS_JSON, payload)
    atomic_write_text(EVENTS_MD, render_markdown(payload))
    return payload
