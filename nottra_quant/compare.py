"""Compare strategies that ran on the same folds with the same costs.

Reads two or more walk-forward result files and writes one Markdown table.
Two extra tables answer two questions:

- does the regime gate help? TrendVol against TrendRegime, fold by fold;
- does the FreqAI model beat fixed rules? Any strategy found in the results.

Every number comes from the stored test-window trades. Nothing is re-simulated
and nothing is invented.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

LABELS = {
    "TrendVol": "Trend following, fixed rules",
    "MeanRevRegime": "Mean reversion, fixed rules",
    "TrendRegime": "Trend following + regime gate",
    "TrendRegimeStake": "Trend following + reduced stake in unstable regime",
    "TrendFreqAI": "FreqAI model",
    "BuyHold": "Buy & hold baseline",
}


def load(paths: list[Path]) -> dict[str, Any]:
    strategies: dict[str, Any] = {}
    for path in paths:
        if not path.exists():
            continue
        payload = json.loads(path.read_text(encoding="utf-8"))
        for name, data in payload.get("strategies", {}).items():
            strategies[name] = data
    return strategies


def _pct(value: float | None, digits: int = 2) -> str:
    return "n/a" if value is None else f"{value:.{digits}f}%"


def _num(value: float | None, digits: int = 2) -> str:
    return "n/a" if value is None else f"{value:.{digits}f}"


def summary_rows(strategies: dict[str, Any]) -> list[list[str]]:
    rows = []
    for name, data in strategies.items():
        m = data["aggregate"]
        rows.append(
            [
                LABELS.get(name, name),
                str(m["trades"]),
                _pct(m["total_return_pct"]),
                _num(m["profit_factor"]),
                _num(m["sharpe"]),
                _pct(m["max_drawdown_pct"]),
                _pct(m["win_rate"] * 100, 1),
                _num(m["expectancy_abs"]),
            ]
        )
    return rows


def fold_returns(strategies: dict[str, Any], names: list[str]) -> list[list[str]]:
    folds = 0
    for name in names:
        if name in strategies:
            folds = max(folds, len(strategies[name]["folds"]))
    rows = []
    for index in range(folds):
        row = [f"Fold {index + 1}"]
        for name in names:
            data = strategies.get(name)
            if not data or index >= len(data["folds"]):
                row.append("n/a")
                continue
            row.append(_pct(data["folds"][index]["test_metrics"]["total_return_pct"]))
        rows.append(row)
    return rows


def build_comparison(paths: list[Path], out: Path, title: str = "Strategy comparison") -> Path:
    strategies = load(paths)
    if not strategies:
        raise ValueError("no results found in the given files")
    lines = [
        f"# {title}",
        "",
        "Same folds, same costs (0.15% per side), same risk rules. Only out-of-sample",
        "test windows count. Paper trading only: these are measurements, not promises.",
        "",
        "## Out-of-sample summary",
        "",
        "| Strategy | Trades | Return | Profit factor | Sharpe | Max drawdown | Win rate | Expectancy (USDT) |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for row in summary_rows(strategies):
        lines.append("| " + " | ".join(row) + " |")

    if "TrendVol" in strategies and "TrendRegime" in strategies:
        lines += [
            "",
            "## Regime gate: with and without",
            "",
            "TrendVol trades always. TrendRegime stays out, and leaves a position,",
            "when volatility, candle width or trend strength is above the limit.",
            "",
            "| Window | TrendVol | TrendRegime |",
            "|---|---|---|",
        ]
        for row in fold_returns(strategies, ["TrendVol", "TrendRegime"]):
            lines.append("| " + " | ".join(row) + " |")

    if "TrendRegimeStake" in strategies:
        lines += [
            "",
            "## Regime defense: stay out, half stake, or full stake",
            "",
            "TrendVol always uses the full stake. TrendRegimeStake keeps the same",
            "entries but uses half the stake when the regime is unstable.",
            "TrendRegime does not enter at all in an unstable regime.",
            "",
            "| Window | TrendVol, full stake | TrendRegimeStake, half stake | TrendRegime, no entry |",
            "|---|---|---|---|",
        ]
        for row in fold_returns(strategies, ["TrendVol", "TrendRegimeStake", "TrendRegime"]):
            lines.append("| " + " | ".join(row) + " |")

    model_names = [name for name in strategies if name == "TrendFreqAI"]
    if model_names:
        rivals = [name for name in ("TrendVol", "TrendRegime", "BuyHold") if name in strategies]
        lines += [
            "",
            "## FreqAI against the fixed rules",
            "",
            "| Window | " + " | ".join(LABELS.get(name, name) for name in rivals + model_names) + " |",
            "|---|" + "---|" * (len(rivals) + len(model_names)),
        ]
        for row in fold_returns(strategies, rivals + model_names):
            lines.append("| " + " | ".join(row) + " |")

    lines += [
        "",
        "## How to read it",
        "",
        "- A negative row means the strategy lost money after costs in this sample.",
        "- The baseline has no stop loss and no take profit on purpose.",
        "- A model that beats the rules on four folds is still a weak claim: the",
        "  folds overlap in market conditions and the sample is small.",
        "",
    ]
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines), encoding="utf-8")
    return out
