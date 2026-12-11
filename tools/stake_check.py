"""Measure the regime stake on the test windows only.

The full walk-forward for this variant costs 20 backtests, because every fold
searches the grid again. This script removes that cost and makes the comparison
tighter: it takes the parameters that the fixed rules already selected on each
training window, then runs only the four test windows. Same windows, same costs,
same starting balance. The only difference from TrendVol is the stake in an
unstable regime.

It is not a new parameter search, and the output says so.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from nottra_quant import walkforward
from nottra_quant.costs import START_BALANCE
from nottra_quant.metrics import Trade, compute_metrics, parse_ts

NOTE = (
    "Test windows only. The parameters are the ones the fixed rules selected on "
    "each training window, so the stake is the only difference from TrendVol."
)
COPY_KEYS = (
    "timeframe",
    "pairs",
    "fee_rate",
    "commission_rate",
    "slippage_pct",
    "start_balance",
    "risk",
    "folds",
)


def main() -> None:
    parser = argparse.ArgumentParser(description="stake-only comparison on the test windows")
    parser.add_argument("--results", default="reports/walkforward.json")
    parser.add_argument("--out", default="reports/walkforward_stake.json")
    parser.add_argument("--strategy", default="TrendRegimeStake")
    args = parser.parse_args()

    source = json.loads(Path(args.results).read_text(encoding="utf-8"))
    reference = source["strategies"]["TrendVol"]["folds"]
    balance = START_BALANCE
    trades: list[Trade] = []
    records = []
    for raw_fold, ref in zip(source["folds"], reference, strict=True):
        window = walkforward.Fold(**raw_fold)
        params = ref["selected_params"]
        name = f"{args.strategy}_f{window.index}_test"
        print(f"fold {window.index + 1}: {window.test_range} with {params}", flush=True)
        stats = walkforward._run_backtest(args.strategy, params, window.test_range, balance, name)
        metrics = walkforward.result_summary(
            stats, balance, parse_ts(window.test_start), parse_ts(window.test_end)
        )
        fold_trades = [Trade.from_freqtrade(trade) for trade in stats.get("trades", [])]
        trades.extend(fold_trades)
        records.append(
            {
                "fold": window.index,
                "selected_params": params,
                "test_metrics": metrics.as_dict(),
                "test_trades": [
                    trade.__dict__
                    | {
                        "open_date": trade.open_date.isoformat(),
                        "close_date": trade.close_date.isoformat(),
                    }
                    for trade in fold_trades
                ],
            }
        )
        balance = metrics.final_balance

    aggregate = compute_metrics(
        trades,
        START_BALANCE,
        parse_ts(source["folds"][0]["test_start"]),
        parse_ts(source["folds"][-1]["test_end"]),
        buy_hold_return=None,
    )
    payload = {key: source[key] for key in COPY_KEYS if key in source}
    payload["method"] = NOTE
    payload["strategies"] = {
        args.strategy: {
            "folds": records,
            "aggregate": aggregate.as_dict(),
            "final_balance": balance,
        }
    }
    payload["buy_hold_by_fold"] = source.get("buy_hold_by_fold", [])
    out = Path(args.out)
    out.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(
        f"{args.strategy}: {aggregate.trades} trades, return {aggregate.total_return_pct:.2f}%, "
        f"profit factor {aggregate.profit_factor:.2f}, max drawdown "
        f"{aggregate.max_drawdown_pct:.2f}%"
    )
    print(f"results: {out}")


if __name__ == "__main__":
    main()
