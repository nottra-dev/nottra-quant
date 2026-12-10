"""Build the report from real walk-forward results.

Input: reports/walkforward.json (written by the walk-forward run) and the
optional data integrity audit. Output: report.md, report.html, trades.csv,
equity.png. Nothing here invents a number: every value comes from the trades
that Freqtrade recorded out of sample.
"""

from __future__ import annotations

import base64
import csv
import html
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from .costs import START_BALANCE  # noqa: E402
from .metrics import Trade, compute_metrics, parse_ts  # noqa: E402

STRATEGY_LABELS = {
    "TrendVol": "Trend following + volatility filter",
    "MeanRevRegime": "Mean reversion + regime filter",
    "BuyHold": "Buy & hold (baseline)",
}


def pct(value: float | None, digits: int = 2) -> str:
    if value is None:
        return "n/a"
    return f"{value:.{digits}f}%"


def num(value: float | None, digits: int = 2) -> str:
    if value is None:
        return "n/a"
    return f"{value:.{digits}f}"


def load_results(path: Path) -> dict[str, Any]:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def fold_trades(results: dict[str, Any], strategy: str) -> list[Trade]:
    trades: list[Trade] = []
    for fold in results["strategies"][strategy]["folds"]:
        for raw in fold["test_trades"]:
            trades.append(
                Trade(
                    pair=raw["pair"],
                    open_date=parse_ts(raw["open_date"]),
                    close_date=parse_ts(raw["close_date"]),
                    open_rate=raw["open_rate"],
                    close_rate=raw["close_rate"],
                    amount=raw["amount"],
                    stake=raw["stake"],
                    fee_open=raw["fee_open"],
                    fee_close=raw["fee_close"],
                    profit_abs=raw["profit_abs"],
                    profit_ratio=raw["profit_ratio"],
                    exit_reason=raw["exit_reason"],
                    enter_tag=raw.get("enter_tag", ""),
                    leverage=raw.get("leverage", 1.0),
                )
            )
    return trades


def buy_hold_total(results: dict[str, Any]) -> float:
    factor = 1.0
    for value in results.get("buy_hold_by_fold", []):
        factor *= 1.0 + value / 100.0
    return (factor - 1.0) * 100.0


def equity_series(results: dict[str, Any], strategy: str) -> tuple[list[datetime], list[float]]:
    dates: list[datetime] = [parse_ts(results["folds"][0]["test_start"])]
    values: list[float] = [START_BALANCE]
    balance = START_BALANCE
    for fold in results["strategies"][strategy]["folds"]:
        for raw in sorted(fold["test_trades"], key=lambda t: t["close_date"]):
            balance += float(raw["profit_abs"])
            dates.append(parse_ts(raw["close_date"]))
            values.append(balance)
        dates.append(parse_ts(fold["test_end"]))
        values.append(balance)
    return dates, values


def drawdown_series(values: list[float]) -> list[float]:
    peak = values[0]
    out = []
    for value in values:
        peak = max(peak, value)
        out.append((value / peak - 1.0) * 100.0)
    return out


def buy_hold_series(results: dict[str, Any]) -> tuple[list[datetime], list[float]]:
    dates: list[datetime] = []
    values: list[float] = []
    value = START_BALANCE
    for fold, ret in zip(results["folds"], results.get("buy_hold_by_fold", []), strict=False):
        dates.extend([parse_ts(fold["test_start"]), parse_ts(fold["test_end"])])
        values.extend([value, value * (1.0 + ret / 100.0)])
        value = values[-1]
    return dates, values


def make_charts(results: dict[str, Any], out_dir: Path) -> Path:
    colors = {"TrendVol": "#1f6feb", "MeanRevRegime": "#bc4c00", "BuyHold": "#6e7781"}
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(11, 8), sharex=True, height_ratios=[2, 1])
    for strategy in results["strategies"]:
        dates, values = equity_series(results, strategy)
        ax1.plot(dates, values, label=STRATEGY_LABELS.get(strategy, strategy), color=colors[strategy])
        ax2.plot(dates, drawdown_series(values), color=colors[strategy], alpha=0.85)
    if results.get("buy_hold_by_fold"):
        dates, values = buy_hold_series(results)
        ax1.plot(dates, values, label="Buy & hold (BTC/USDT, net fees)", color="#1a7f37", linestyle="--")
    ax1.axhline(START_BALANCE, color="#8b949e", linewidth=0.8, linestyle=":")
    ax1.set_title("Out-of-sample equity, stitched folds")
    ax1.set_ylabel("Balance (USDT)")
    ax1.grid(alpha=0.25)
    ax1.legend(loc="upper left", fontsize=8, frameon=False)
    ax2.set_title("Drawdown")
    ax2.set_ylabel("%")
    ax2.grid(alpha=0.25)
    fig.autofmt_xdate()
    fig.tight_layout()
    path = out_dir / "equity.png"
    fig.savefig(path, dpi=140)
    plt.close(fig)
    return path


def _summary_rows(results: dict[str, Any]) -> list[list[str]]:
    rows = []
    bh = buy_hold_total(results)
    for strategy, data in results["strategies"].items():
        m = data["aggregate"]
        rows.append(
            [
                STRATEGY_LABELS.get(strategy, strategy),
                str(m["trades"]),
                pct(m["total_return_pct"]),
                num(m["profit_factor"]),
                num(m["sharpe"]),
                num(m["sortino"]),
                pct(m["max_drawdown_pct"]),
                pct(m["win_rate"] * 100, 1),
                num(m["expectancy_abs"], 2),
                pct(m["exposure_pct"], 1),
            ]
        )
    rows.append(
        [
            "Buy & hold (BTC/USDT, net fees)",
            "1",
            pct(bh),
            "n/a",
            "n/a",
            "n/a",
            "n/a",
            "n/a",
            "n/a",
            "100%",
        ]
    )
    return rows


def _fold_rows(results: dict[str, Any]) -> list[list[str]]:
    rows = []
    for strategy, data in results["strategies"].items():
        for fold in data["folds"]:
            m = fold["test_metrics"]
            params = ", ".join(f"{k}={v}" for k, v in fold["selected_params"].items()) or "none"
            rows.append(
                [
                    STRATEGY_LABELS.get(strategy, strategy),
                    f"fold {fold['fold'] + 1}",
                    f"{fold['test_start'][:10]} to {fold['test_end'][:10]}",
                    params,
                    str(m["trades"]),
                    pct(m["total_return_pct"]),
                    num(m["profit_factor"]),
                    pct(m["max_drawdown_pct"]),
                ]
            )
    return rows


def md_table(headers: list[str], rows: list[list[str]]) -> str:
    lines = ["| " + " | ".join(headers) + " |", "|" + "|".join(["---"] * len(headers)) + "|"]
    for row in rows:
        lines.append("| " + " | ".join(row) + " |")
    return "\n".join(lines)


def html_table(headers: list[str], rows: list[list[str]], classes: str = "") -> str:
    head = "".join(f"<th>{html.escape(h)}</th>" for h in headers)
    body = "".join(
        "<tr>" + "".join(f"<td>{html.escape(cell)}</td>" for cell in row) + "</tr>" for row in rows
    )
    return f'<table class="{classes}"><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>'


def build_report(
    results_path: Path,
    out_dir: Path,
    integrity_path: Path | None = None,
) -> dict[str, Path]:
    results = load_results(results_path)
    out_dir.mkdir(parents=True, exist_ok=True)
    chart = make_charts(results, out_dir)
    headers = [
        "Strategy",
        "Trades",
        "Return",
        "Profit factor",
        "Sharpe",
        "Sortino",
        "Max drawdown",
        "Win rate",
        "Expectancy",
        "Exposure",
    ]
    summary_rows = _summary_rows(results)
    fold_rows = _fold_rows(results)
    bh = buy_hold_total(results)

    trades_csv = out_dir / "trades.csv"
    all_rows = []
    for strategy, data in results["strategies"].items():
        for fold in data["folds"]:
            for raw in fold["test_trades"]:
                all_rows.append(
                    {
                        "strategy": strategy,
                        "fold": fold["fold"] + 1,
                        "pair": raw["pair"],
                        "open_date": raw["open_date"],
                        "close_date": raw["close_date"],
                        "open_rate": raw["open_rate"],
                        "close_rate": raw["close_rate"],
                        "stake": raw["stake"],
                        "exit_reason": raw["exit_reason"],
                        "profit_abs": raw["profit_abs"],
                        "profit_pct": raw["profit_ratio"] * 100.0,
                    }
                )
    with trades_csv.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(all_rows[0].keys()) if all_rows else ["strategy"])
        writer.writeheader()
        writer.writerows(all_rows)

    per_fold_bh = results.get("buy_hold_by_fold", [])
    integrity_text = "No integrity audit was attached to this report."
    if integrity_path and Path(integrity_path).exists():
        audit = json.loads(Path(integrity_path).read_text(encoding="utf-8"))
        ok = all(item.get("ok") for item in audit.get("files", []))
        integrity_text = (
            f"Audited {len(audit.get('files', []))} cache files. "
            f"All checks passed: {'yes' if ok else 'no'}. "
            f"Details: {Path(integrity_path).name}."
        )

    generated = results.get("generated_at", datetime.now(UTC).isoformat())
    md = f"""# Nottra Quant: out-of-sample report

Generated {generated}. Every number below comes from trades Freqtrade closed
inside a test window. Parameters were selected on the training window only.

## Setup

- Engine: Freqtrade {results.get("freqtrade_version", "pinned in requirements.txt")}
- Timeframe: {results["timeframe"]}. Pairs: {", ".join(results["pairs"])}.
- Fee: 0.10% per side. Slippage: {results["slippage_pct"] * 100:.2f}% per side. The engine charges the sum, {results["fee_rate"] * 100:.2f}% per side.
- Start balance: {results["start_balance"]:.0f} USDT. Stake: {results["risk"]["stake_pct"] * 100:.0f}% of equity, one position at a time.
- Stop loss {results["risk"]["stoploss_pct"] * 100:.0f}% and take profit {results["risk"]["takeprofit_pct"] * 100:.0f}%. No leverage.
- Daily loss stop {results["risk"]["max_daily_loss_pct"] * 100:.0f}%, weekly loss stop {results["risk"]["max_weekly_loss_pct"] * 100:.0f}%.

## Out-of-sample results

{md_table(headers, summary_rows)}

Buy & hold over the same stitched test period, net of fees: **{pct(bh)}**.
The strategy return is the stitched out-of-sample result, not an annualised
number and not a promise. A negative row means the strategy lost money after
costs in this sample.

![Equity and drawdown](equity.png)

## Folds

{md_table(["Strategy", "Fold", "Test window", "Selected on train", "Trades", "Return", "Profit factor", "Max drawdown"], fold_rows)}

Buy & hold by fold: {", ".join(pct(v) for v in per_fold_bh) if per_fold_bh else "n/a"}.

## Trades

Full list: `trades.csv`. Each row has entry, exit, exit reason and result.
The HTML version shows the same table on the page.

## Data integrity

{integrity_text}

## Limits

- Out-of-sample means out of the parameter search. The fold boundaries were
  chosen by us, and the three strategies were written after looking at crypto
  markets. Both are sources of bias that no test can remove.
- Coinbase public candles are used for one venue. Another venue, pair or period
  can give a different result.
- The fee is 0.1% per side. Coinbase Advanced taker fees are higher at low
  volume, so real costs can be larger than the model.
- Slippage is a fixed 0.05%. Real slippage moves with size and volatility.
- Stop loss fills are modelled at the stop price. A gap can fill worse.
- Paper trading uses the same engine and costs, but it is not a live order and
  it does not model exchange outages or partial fills.
- No result here is investment advice. The system measures; it does not predict.
"""
    md_path = out_dir / "report.md"
    md_path.write_text(md, encoding="utf-8")

    chart_b64 = base64.b64encode(chart.read_bytes()).decode("ascii")
    trade_headers = ["Strategy", "Fold", "Pair", "Entry", "Exit", "Entry price", "Exit price", "Reason", "Result USDT", "Result %"]
    trade_rows = [
        [
            STRATEGY_LABELS.get(row["strategy"], row["strategy"]),
            str(row["fold"]),
            row["pair"],
            row["open_date"][:19].replace("T", " "),
            row["close_date"][:19].replace("T", " "),
            f"{row['open_rate']:.2f}",
            f"{row['close_rate']:.2f}",
            row["exit_reason"],
            f"{row['profit_abs']:.2f}",
            f"{row['profit_pct']:.2f}%",
        ]
        for row in all_rows
    ]
    page = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Nottra Quant: out-of-sample report</title>
<style>
:root {{ --ink: #111; --muted: #555; --line: #d0d7de; --bg: #fff; --accent: #1f6feb; }}
* {{ box-sizing: border-box; }}
body {{ margin: 0; background: var(--bg); color: var(--ink); font: 16px/1.55 system-ui, -apple-system, "Segoe UI", sans-serif; }}
main {{ max-width: 1100px; margin: 0 auto; padding: 32px 20px 80px; }}
h1 {{ font-size: 2rem; line-height: 1.2; margin: 0 0 8px; }}
h2 {{ font-size: 1.35rem; margin: 40px 0 12px; }}
p, li {{ color: var(--muted); }}
table {{ border-collapse: collapse; width: 100%; font-size: 0.85rem; margin: 12px 0 24px; }}
th, td {{ border-bottom: 1px solid var(--line); padding: 7px 8px; text-align: right; white-space: nowrap; }}
th:first-child, td:first-child {{ text-align: left; }}
thead th {{ position: sticky; top: 0; background: var(--bg); }}
img {{ width: 100%; height: auto; border: 1px solid var(--line); }}
.note {{ border-left: 3px solid var(--accent); padding-left: 14px; }}
.scroll {{ overflow-x: auto; }}
code {{ font-size: 0.9em; }}
</style>
</head>
<body>
<main>
<h1>Nottra Quant: out-of-sample report</h1>
<p>Generated {html.escape(generated)}. Trades closed in test windows only.</p>
<p class="note">Fee 0.10% per side plus slippage {results["slippage_pct"] * 100:.2f}% per side (engine fee {results["fee_rate"] * 100:.2f}%),
{results["risk"]["stake_pct"] * 100:.0f}% stake, one position, no leverage. Buy &amp; hold over the same period:
<strong>{pct(bh)}</strong>.</p>
<h2>Summary</h2>
<div class="scroll">{html_table(headers, summary_rows)}</div>
<h2>Equity and drawdown</h2>
<img src="data:image/png;base64,{chart_b64}" alt="Equity curves and drawdown for the three strategies">
<h2>Folds</h2>
<div class="scroll">{html_table(["Strategy", "Fold", "Test window", "Selected on train", "Trades", "Return", "Profit factor", "Max drawdown"], fold_rows)}</div>
<h2>Trades</h2>
<div class="scroll">{html_table(trade_headers, trade_rows)}</div>
<h2>Data integrity</h2>
<p>{html.escape(integrity_text)}</p>
<h2>Limits</h2>
<ul>
<li>Parameters were chosen on training windows only. Fold boundaries and strategy design are still human choices.</li>
<li>One venue (Coinbase), two pairs, 1h candles. Other data can change the result.</li>
<li>Slippage is fixed. Stop loss fills assume the stop price, not the next price after a gap.</li>
<li>Paper trading is simulated. It is not advice and it is not a promise of future return.</li>
</ul>
</main>
</body>
</html>
"""
    html_path = out_dir / "report.html"
    html_path.write_text(page, encoding="utf-8")
    return {"markdown": md_path, "html": html_path, "csv": trades_csv, "chart": chart}


def metrics_from_trades(trades: list[Trade], start: datetime, end: datetime) -> dict[str, Any]:
    return compute_metrics(trades, START_BALANCE, start, end).as_dict()
