"""Command line for the research pipeline.

Examples:
    nottra-quant data --start 2022-12-01 --end 2026-06-01
    nottra-quant audit
    nottra-quant walkforward --start 2023-06-01 --end 2026-06-01
    nottra-quant report
    nottra-quant paper-cycle --last 500
"""

from __future__ import annotations

import argparse
import json
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from .costs import FEE_RATE, PAIRS, SLIPPAGE_PCT, START_BALANCE, TIMEFRAME
from .data import check_integrity, load_cached_ohlcv, update_cache
from .paper import PaperBroker
from .signals import TREND_DEFAULTS, trend_entry, trend_exit
from .walkforward import (
    DATA_DIR,
    RESULTS_DIR,
    STRATEGIES,
    make_folds,
    run_walkforward,
    save_results,
)

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "reports"


def download_data(start: str, end: str) -> None:
    """Download Coinbase public candles: 1h for the study, recent 1m for the dry run."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    start_ts = datetime.fromisoformat(start).replace(tzinfo=UTC)
    end_ts = datetime.fromisoformat(end).replace(tzinfo=UTC)
    for pair in PAIRS:
        path = update_cache(pair, TIMEFRAME, start_ts, end_ts, DATA_DIR)
        print(f"{pair} {TIMEFRAME}: {path.name}")
    recent_end = datetime.now(UTC)
    path = update_cache("BTC/USDT", "1m", recent_end - timedelta(days=2), recent_end, DATA_DIR)
    print(f"BTC/USDT 1m: {path.name}")


def audit_data() -> dict[str, Any]:
    files = sorted(DATA_DIR.glob("*.feather"))
    reports = []
    for path in files:
        pair, timeframe = path.stem.rsplit("-", 1)
        pair = pair.replace("_", "/")
        df = load_cached_ohlcv(path)
        report = check_integrity(df, timeframe, source=str(path.name), pair=pair)
        reports.append(report.as_dict())
    ok = all(r["ok"] for r in reports) and bool(reports)
    payload = {"ok": ok, "files": reports}
    REPORTS.mkdir(parents=True, exist_ok=True)
    (REPORTS / "data_integrity.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
    for report in reports:
        status = "ok" if report["ok"] else f"{len(report['issues'])} issues"
        print(
            f"{report['pair']} {report['timeframe']}: {report['candles']} candles, "
            f"{report['first']} to {report['last']}, {status}"
        )
    return payload


def walkforward(args: argparse.Namespace) -> None:
    result = run_walkforward(
        datetime.fromisoformat(args.start),
        datetime.fromisoformat(args.end),
        train_days=args.train_days,
        test_days=args.test_days,
        count=args.folds,
    )
    path = save_results(result, REPORTS / "walkforward.json")
    print(f"walk-forward results: {path}")
    for strategy, data in result["strategies"].items():
        m = data["aggregate"]
        print(
            f"{strategy}: {m['trades']} trades, return {m['total_return_pct']:.2f}%, "
            f"profit factor {m['profit_factor']}, max drawdown {m['max_drawdown_pct']:.2f}%"
        )


def report(args: argparse.Namespace) -> None:
    from .report import build_report

    paths = build_report(
        Path(args.results),
        Path(args.out_dir),
        integrity_path=REPORTS / "data_integrity.json",
    )
    for name, path in paths.items():
        print(f"{name}: {path}")


def paper_trades(db_path: str) -> None:
    """Print the trades Freqtrade recorded during the dry run."""
    path = Path(db_path)
    if not path.exists():
        raise SystemExit(f"no dry-run database at {path}. Start the dry run first.")
    connection = sqlite3.connect(path)
    rows = connection.execute(
        "select pair, open_date, close_date, open_rate, close_rate, stake_amount, "
        "close_profit_abs, exit_reason from trades order by id"
    ).fetchall()
    if not rows:
        print("no trades yet")
        return
    print(f"{len(rows)} trades in {path}")
    for row in rows:
        pair, open_date, close_date, open_rate, close_rate, stake, profit, reason = row
        closed = close_date is not None
        result = f"{profit:.4f}" if closed and profit is not None else "open"
        print(
            f"{pair} {str(open_date)[:19]} -> {str(close_date)[:19] if closed else 'open'} "
            f"entry {open_rate:.2f} exit {close_rate if close_rate is None else round(close_rate, 2)} "
            f"stake {stake:.2f} result {result} reason {reason}"
        )


def paper_cycle(args: argparse.Namespace) -> None:
    """Offline paper cycle on cached candles. Same fees, slippage and stops."""
    path = DATA_DIR / f"BTC_USDT-{TIMEFRAME}.feather"
    if not path.exists():
        raise SystemExit(f"missing data: {path}. Run 'nottra-quant data' first.")
    df = load_cached_ohlcv(path).tail(args.last).reset_index(drop=True)
    broker = PaperBroker(
        Path(args.state),
        start_balance=START_BALANCE,
        fee_rate=FEE_RATE,
        slippage_pct=SLIPPAGE_PCT,
    )
    entries = trend_entry(df, TREND_DEFAULTS)
    exits = trend_exit(df, TREND_DEFAULTS)
    for index, row in df.iterrows():
        signal = None
        if entries.iloc[index]:
            signal = "enter"
        elif exits.iloc[index]:
            signal = "exit"
        candle = {
            "date": row["date"].isoformat(),
            "open": row["open"],
            "high": row["high"],
            "low": row["low"],
            "close": row["close"],
            "pair": "BTC/USDT",
        }
        broker.on_candle(candle, signal)
    broker.save()
    print(f"candles: {len(df)}")
    print(f"trades: {len(broker.state.trades)}")
    print(f"final equity: {broker.equity:.2f}")
    for trade in broker.state.trades[-args.show :]:
        print(
            f"{trade.entry_ts[:10]} -> {trade.exit_ts[:10]} {trade.exit_reason}: "
            f"{trade.pnl_abs:.2f} ({trade.pnl_pct * 100:.2f}%)"
        )
    print(f"state: {broker.state_path}")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="nottra-quant", description="Crypto research, paper trading only")
    sub = parser.add_subparsers(dest="command", required=True)

    data_cmd = sub.add_parser("data", help="download public Coinbase candles into the local cache")
    data_cmd.add_argument("--start", default="2022-12-01")
    data_cmd.add_argument("--end", default="2026-06-01")

    sub.add_parser("audit", help="check the cache for gaps, duplicates and invalid values")

    wf = sub.add_parser("walkforward", help="run the walk-forward study")
    wf.add_argument("--start", default="2023-06-01")
    wf.add_argument("--end", default="2026-06-01")
    wf.add_argument("--train-days", type=int, default=270)
    wf.add_argument("--test-days", type=int, default=180)
    wf.add_argument("--folds", type=int, default=4)

    rep = sub.add_parser("report", help="build the report from the walk-forward results")
    rep.add_argument("--results", default=str(REPORTS / "walkforward.json"))
    rep.add_argument("--out-dir", default=str(REPORTS))

    trades = sub.add_parser("paper-trades", help="print the trades recorded by the Freqtrade dry run")
    trades.add_argument("--db", default=str(ROOT / "paper" / "trades.sqlite"))

    paper = sub.add_parser("paper-cycle", help="run the offline paper broker on cached candles")
    paper.add_argument("--state", default=str(ROOT / "paper" / "offline_state.json"))
    paper.add_argument("--last", type=int, default=2000)
    paper.add_argument("--show", type=int, default=10)

    args = parser.parse_args(argv)
    if args.command == "data":
        download_data(args.start, args.end)
        audit = audit_data()
        raise SystemExit(0 if audit["ok"] else 1)
    if args.command == "audit":
        audit = audit_data()
        raise SystemExit(0 if audit["ok"] else 1)
    if args.command == "walkforward":
        walkforward(args)
    elif args.command == "report":
        report(args)
    elif args.command == "paper-cycle":
        paper_cycle(args)
    elif args.command == "paper-trades":
        paper_trades(args.db)


def summary_command() -> None:
    print("strategies:", ", ".join(STRATEGIES))
    print("folds:", len(make_folds(datetime(2023, 6, 1), datetime(2026, 6, 1), 270, 180, 4)))
    print("results dir:", RESULTS_DIR)


if __name__ == "__main__":
    main()
