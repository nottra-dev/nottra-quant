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
from .lab_runner import LAB_JSON, LAB_MD, run_lab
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
    strategies = [name.strip() for name in args.strategies.split(",")] if args.strategies else None
    result = run_walkforward(
        datetime.fromisoformat(args.start),
        datetime.fromisoformat(args.end),
        train_days=args.train_days,
        test_days=args.test_days,
        count=args.folds,
        strategies=strategies,
    )
    path = save_results(result, Path(args.out))
    print(f"walk-forward results: {path}")
    for strategy, data in result["strategies"].items():
        m = data["aggregate"]
        print(
            f"{strategy}: {m['trades']} trades, return {m['total_return_pct']:.2f}%, "
            f"profit factor {m['profit_factor']}, max drawdown {m['max_drawdown_pct']:.2f}%"
        )


def decisions(args: argparse.Namespace) -> None:
    from .decisions import DecisionLog

    log = DecisionLog(args.db)
    try:
        log.attach_outcomes()
        summary = log.summary()
        print(json.dumps(summary, indent=2, default=str))
        rows = log.rows(limit=args.limit)
        for row in reversed(rows):
            outcome = f"{row.outcome} {row.outcome_pct:.2f}%" if row.outcome_pct is not None else "open"
            print(f"{row.ts[:19]} {row.pair} {row.signal:5s} {row.price} {row.reason} -> {outcome}")
    finally:
        log.close()


def learn(args: argparse.Namespace) -> None:
    from .learning import run_learning, save_learning

    result = run_learning(
        datetime.fromisoformat(args.start),
        datetime.fromisoformat(args.end),
        train_days=args.train_days,
        test_days=args.test_days,
        count=args.folds,
        data_dir=Path(args.data_dir) if args.data_dir else None,
    )
    path = save_learning(result, Path(args.out))
    summary = result["summary"]
    print(f"learning results: {path}")
    print(
        f"windows: {summary['with_test_events']}/{summary['fold_pair_combinations']} with events, "
        f"calibration better in {summary['brier_improved']}, "
        f"kept win rate {summary['kept_win_rate_pct']}%, "
        f"skipped win rate {summary['skipped_win_rate_pct']}% "
        f"({summary['skipped_events']} skipped)"
    )


def compare(args: argparse.Namespace) -> None:
    from .compare import build_comparison

    paths = [Path(name.strip()) for name in args.results.split(",") if name.strip()]
    path = build_comparison(paths, Path(args.out))
    print(f"comparison: {path}")


def weekly(args: argparse.Namespace) -> None:
    if getattr(args, "auto", False):
        from .weekly_report import build_report

        path = build_report()
        print(f"weekly report: {path}")
        print(path.read_text(encoding="utf-8"))
        return
    from .sqlite_health import check_sqlite, corrupt_message
    from .weekly import build_weekly

    health = check_sqlite(Path(args.db))
    if Path(args.db).exists() and not health["ok"]:
        raise SystemExit(corrupt_message(Path(args.db), health["reason"]))
    path = build_weekly(
        db_path=Path(args.db),
        learning_path=Path(args.learning),
        walkforward_path=Path(args.walkforward),
        out_path=Path(args.out),
        days=args.days,
    )
    print(f"weekly report: {path}")


def risk(args: argparse.Namespace) -> None:
    from .dashboard import write_risk_state
    from .protection import ProtectionGuard, load_limits

    guard = ProtectionGuard(load_limits(args.config), args.state)
    status = guard.status()
    write_risk_state(guard)
    if args.json:
        print(json.dumps(status, indent=2))
        return
    print(f"protection config: {args.config}")
    print(f"state file: {args.state}")
    for name, value in status["limits"].items():
        print(f"  limit {name}: {value}")
    state = status["state"]
    print(
        f"peak equity {state['peak_equity']:.2f}, last equity "
        f"{state['last_equity']:.2f}, day {state['day'] or 'n/a'}"
    )
    print(
        f"daily loss {status['daily_loss_pct']:.2f}%, "
        f"drawdown {status['drawdown_pct']:.2f}%"
    )
    if state["halted"]:
        print(f"HALTED by {state['halt_limit']}: {state['halt_reason']}")
        print("run: nottra-quant risk-resume")
    else:
        print("entries allowed")


def risk_resume(args: argparse.Namespace) -> None:
    from .protection import ProtectionGuard, load_limits

    guard = ProtectionGuard(load_limits(args.config), args.state)
    message = guard.resume(datetime.now(UTC), args.note)
    print(f"risk-resume: {message}")


def paper_reset(args: argparse.Namespace) -> None:
    from .decisions import DecisionLog
    from .protection import ProtectionGuard, load_limits
    from .session import reset_protection_state

    state_path = Path(args.state)
    archived = reset_protection_state(state_path)
    log = DecisionLog(ROOT / "paper" / "decisions.sqlite")
    try:
        guard = ProtectionGuard(load_limits(args.config), state_path, log=log)
        # After archiving there is no state file, so load the old numbers
        # from the archive for the log row.
        if archived:
            before_payload = json.loads(Path(archived).read_text(encoding="utf-8"))
            from .protection import ProtectionState

            known = {f.name for f in __import__("dataclasses").fields(ProtectionState)}
            guard.state = ProtectionState(**{k: v for k, v in before_payload.items() if k in known})
        result = guard.paper_reset(datetime.now(UTC), pair=args.pair, note=args.note)
    finally:
        log.close()
    if args.json:
        print(json.dumps(result, indent=2, default=str))
        return
    before = result["before"]
    after = result["after"]
    print(
        f"paper-reset: was halted={before.get('halted')} at peak "
        f"{before.get('peak_equity')} (last {before.get('last_equity')}); "
        f"fresh state peak=last={after['peak_equity']} at {result['reset_ts']}"
    )
    print(f"archived previous state: {archived}")
    print("traced in the decision log as limit=paper_reset")


def market_events_cmd(args: argparse.Namespace) -> None:
    from .events import EVENTS_JSON, EVENTS_MD, write_events

    payload = write_events()
    for row in payload["events"]:
        print(
            f"{row.get('date')} {row.get('name')} ({row.get('kind')}): "
            f"max drop {row.get('max_drawdown_pct')} days to trough "
            f"{row.get('days_to_trough')} days to recovery {row.get('days_to_recovery')}"
        )
    print(f"json: {EVENTS_JSON}")
    print(f"report: {EVENTS_MD}")


def market_eval_cmd(args: argparse.Namespace) -> None:
    from .market_eval import EVAL_JSON, EVAL_MD, verdict_lines, write_evaluation

    payload = write_evaluation()
    for line in verdict_lines(payload):
        print(line)
    print(f"json: {EVAL_JSON}")
    print(f"report: {EVAL_MD}")


def trendh4_check_cmd(args: argparse.Namespace) -> None:
    from .trendh4_check import CHECK_JSON, CHECK_MD, write_check

    payload = write_check()
    decision = payload.get("decision") or {}
    checks = decision.get("checks") or {}
    insample = payload.get("insample") or {}
    filtered = insample.get("filtered") or {}
    plain = insample.get("plain") or {}
    reference = insample.get("reference") or {}
    oos_filtered = (payload.get("out_of_sample") or {}).get("filtered") or {}
    oos_reference = (payload.get("out_of_sample") or {}).get("reference") or {}
    print(
        f"TrendH4 in-sample: filtered {filtered.get('total_return_pct')}% "
        f"({filtered.get('trades')} trades) vs plain {plain.get('total_return_pct')}% "
        f"vs buy&hold {reference.get('total_return_pct')}%"
    )
    print(
        f"out-of-sample: filtered {oos_filtered.get('total_return_pct')}% "
        f"vs buy&hold {oos_reference.get('total_return_pct')}%"
    )
    print(f"enable_for_trendh4: {decision.get('enable_for_trendh4')} checks={checks}")
    print(f"json: {CHECK_JSON}")
    print(f"report: {CHECK_MD}")


def forward_paper_cmd(args: argparse.Namespace) -> None:
    from .forward import LOG, STATE, record_once

    row = record_once(Path(args.log) if args.log else LOG, Path(args.state) if args.state else STATE)
    if row.get("duplicate"):
        print(f"forward date: {row['date']} gia registrato (nessun duplicato) value: {row['portfolio_value']}")
    else:
        print(f"forward date: {row['date']} value: {row['portfolio_value']} rebalance: {row['rebalance']}")
    print(f"weights: {row['weights']}")
    print(f"asset_prices: {row.get('asset_prices')}")
    print(f"log: {args.log or LOG}")


def notify_test_cmd(args: argparse.Namespace) -> None:
    from .notify import LOG as NLOG
    from .notify import send_test

    result = send_test(log_path=Path(args.log) if args.log else NLOG)
    print(f"notify-test: consegnato={result['delivered']} dettaglio: {result['detail']}")
    print(f"topic: {result['topic']} url: {result['url']}")
    print(f"tempo POST: {result['post_seconds']}s")
    print(f"tempo evento->arrivo (misurato via flusso ntfy): {result['arrival_seconds']}")
    print(f"{result['arrival_note']}")
    print(f"messaggio: {result['message']}")
    print(f"registro: {args.log or NLOG} (l'evento resta qui anche se ntfy non risponde)")


def multiasset_risk_cmd(args: argparse.Namespace) -> None:
    from .multiasset_risk import RISK_JSON, RISK_MD, write_risk

    payload = write_risk()
    btc = payload.get("btc_buy_hold") or {}
    print(f"btc_buy_hold: return {btc.get('total_return_pct')}% sharpe {btc.get('sharpe')} calmar {btc.get('calmar')}")
    for label, d in (payload.get("full") or {}).items():
        dec = (payload.get("decisions") or {}).get(label) or {}
        print(f"{label}: return {d.get('total_return_pct')}% dd {d.get('max_drawdown_pct')}% sharpe {d.get('sharpe')} calmar {d.get('calmar')} passes={dec.get('passes_block10_rule')}")
    print(f"window: {(payload.get('window') or {}).get('start')} to {(payload.get('window') or {}).get('end')}")
    print(f"json: {RISK_JSON}")
    print(f"report: {RISK_MD}")


def multiasset_cmd(args: argparse.Namespace) -> None:
    from .multiasset import MULTI_JSON, MULTI_MD, write_multiasset

    payload = write_multiasset()
    full = payload.get("full") or {}
    for label in ("multi_trend_all", "equal_weight_all", "multi_trend_crypto", "btc_buy_hold"):
        d = full.get(label) or {}
        print(f"{label}: return {d.get('total_return_pct')}% dd {d.get('max_drawdown_pct')}% sharpe {d.get('sharpe')} changes {d.get('changes')}")
    print(f"window: {(payload.get('window') or {}).get('start')} to {(payload.get('window') or {}).get('end')}")
    print(f"json: {MULTI_JSON}")
    print(f"report: {MULTI_MD}")


def block8_compare_cmd(args: argparse.Namespace) -> None:
    from .block8_compare import COMPARE_JSON, COMPARE_MD, write_comparison

    payload = write_comparison()
    ref = payload.get("reference") or {}
    print(f"buy&hold in-sample: {ref.get('insample_return_pct')}%  out-of-sample: {ref.get('oos_return_pct')}%")
    for name, data in (payload.get("results") or {}).items():
        oos = data.get("out_of_sample") or {}
        ins = data.get("insample") or {}
        print(f"{name}: in-sample {ins.get('total_return_pct')}% ({ins.get('trades')} trades) | oos {oos.get('total_return_pct')}% ({oos.get('trades')} trades) | {data.get('verdict')}")
    print(f"json: {COMPARE_JSON}")
    print(f"report: {COMPARE_MD}")


def live_measure_cmd(args: argparse.Namespace) -> None:
    """Record at least --ticks real ticks and print measured latency stats."""
    import time

    from .livefeed import LiveFeed

    feed = LiveFeed(args.url)
    feed.start()
    try:
        deadline = time.monotonic() + max(10.0, float(args.seconds))
        while len(feed.tick_log) < int(args.ticks) and time.monotonic() < deadline:
            time.sleep(0.1)
    finally:
        stats = feed.tick_stats()
        feed.stop()
    print(json.dumps(stats, indent=2))
    if stats["ticks"] < int(args.ticks):
        print(f"STOP: only {stats['ticks']} ticks received; missing part is non misurato")


def sentiment_cmd(args: argparse.Namespace) -> None:
    from .sentiment import current_sentiment

    payload = current_sentiment()
    if args.json:
        print(json.dumps(payload, indent=2, default=str))
        return
    print(f"sentiment {payload.get('score')} at {payload.get('updated_at')}")
    print(f"explanation: {payload.get('explanation')}")
    print(f"fear_greed: {payload.get('fear_greed')}")
    print(f"news component: {payload.get('news')}")
    for item in payload.get("items", [])[:5]:
        print(f"  {item.get('date')} [{item.get('source')}] {item.get('title')}")
    if payload.get("news_errors"):
        print(f"source errors (tolerated): {payload['news_errors']}")


def dashboard(args: argparse.Namespace) -> None:
    from .dashboard import serve

    serve(host=args.host, port=args.port, coinbase_url=args.coinbase_url, open_browser=not args.no_open, live_ws_url=args.live_ws_url, no_live_feed=args.no_live_feed)


def supervisor(args: argparse.Namespace) -> None:
    from .supervisor import Supervisor

    watch = Supervisor(max_restarts=args.max_restarts, interval_seconds=args.interval)
    if args.once:
        print(json.dumps(watch.check_once(), indent=2, default=str))
    elif args.status:
        print(json.dumps(watch.state(), indent=2, default=str))
    else:
        print(f"supervisor watching every {args.interval:g}s, ceiling {args.max_restarts} restarts/hour")
        try:
            watch.run_forever()
        except KeyboardInterrupt:
            print("supervisor stopped")


def compare_context(args: argparse.Namespace) -> None:
    from .context_eval import write_comparison

    path = write_comparison(Path(args.out))
    print(f"context comparison: {path}")


def equity_history_cmd(args: argparse.Namespace) -> None:
    from .equity_history import load_history

    payload = load_history(args.window)
    if args.json:
        print(json.dumps(payload, indent=2, default=str))
        return
    if not payload["available"]:
        print(f"non disponibile: {payload['reason']}")
        print(f"starts from: {payload['starts_from']}")
        return
    print(f"points: {payload['points']}, from {payload['first_ts']} to {payload['last_ts']}")
    for point in payload["series"][-5:]:
        print(f"{point['ts']} equity {point['equity']} drawdown {point['drawdown_pct']:.2f}%")


def strategies_cmd(args: argparse.Namespace) -> None:
    """Run the whole strategy lab from one command and write the report."""
    start = datetime.fromisoformat(args.start).replace(tzinfo=UTC)
    end = datetime.fromisoformat(args.end).replace(tzinfo=UTC)
    payload = run_lab(start, end, args.train_days, args.test_days, args.folds)
    print(f"strategies measured: {len(payload['strategies'])}")
    for name, data in payload["strategies"].items():
        metrics = data.get("metrics") or {}
        print(
            f"  {name}: trades={metrics.get('trades')} "
            f"return={metrics.get('total_return_pct')} "
            f"drawdown={metrics.get('max_drawdown_pct')}"
        )
    print(f"json: {LAB_JSON}")
    print(f"report: {LAB_MD}")


def lab26_cmd(args: argparse.Namespace) -> None:
    """Block 26: run the strategy lab (catalog, gate), write the table."""
    from .strategy_lab import LAB_JSON as LAB26_JSON
    from .strategy_lab import LAB_MD as LAB26_MD
    from .strategy_lab import run_lab as run_lab26

    payload = run_lab26()
    rows = payload["strategies"]
    admitted = [r for r in rows if r["admitted"]]
    print(f"Block 26 strategy lab: {len(rows)} tried, {len(admitted)} admitted, "
          f"{len(rows) - len(admitted)} discarded")
    print(f"reference Sharpe (out-of-sample): {payload['reference_sharpe']}")
    for r in rows:
        print(f"  {r['name']}: {r['verdict']} sharpe={r['oos']['sharpe']} "
              f"return={r['oos']['total_return_pct']}% dd={r['oos']['max_drawdown_pct']}%")
    print(f"json: {LAB26_JSON}")
    print(f"report: {LAB26_MD}")


def feeds_cmd(args: argparse.Namespace) -> None:
    """Block 43: one real read of the three public feeds, saved as proof."""
    import json as _json

    from .feeds import feeds_table_text, run_feeds, write_reports

    raw = str(getattr(args, "symbols", "") or "")
    symbols = tuple(s.strip() for s in raw.split(",") if s.strip())
    result = run_feeds(symbols or None)
    paths = write_reports(result)
    if getattr(args, "json", False):
        print(_json.dumps(result, ensure_ascii=False, indent=1, default=str))
        return
    print(feeds_table_text(result))
    print()
    print(f"esito: {result['measured_note']}")
    print(f"scritti: {paths['json']} e {paths['md']}")


def data_sources_cmd(args: argparse.Namespace) -> None:
    """Block 27: probe every data source with a real request."""
    from .data_sources import probe_sources

    rows = probe_sources()
    for r in rows:
        ms = f"{r['ms']} ms" if r["ms"] is not None else "-"
        extra = f" rows={r['rows']}" if r.get("rows") else ""
        err = f" error={r['error']}" if r.get("error") else ""
        print(f"{r['source']}: {r['status']} ({ms}) asset={r['asset']}{extra}{err}")


def session_pause(args: argparse.Namespace) -> None:
    from .session import set_paused

    print(set_paused(True, args.reason or "paused by the operator"))


def session_stop(args: argparse.Namespace) -> None:
    from .session import set_paused, stop

    print(stop())
    print(set_paused(True, args.reason or "stopped by the operator"))


def session_restart(args: argparse.Namespace) -> None:
    from .session import restart

    print(restart(mode_state=_mode_state()))


def session_start(args: argparse.Namespace) -> None:
    from .session import set_paused, start, status

    print(set_paused(False, args.reason or "started by the operator"))
    print(start(mode_state=_mode_state()))
    print(f"state: {status()}")


def session_resume(args: argparse.Namespace) -> None:
    from .session import set_paused, status

    print(set_paused(False, args.reason or "resumed by the operator"))
    print(f"state: {status()}")


def extended_universe_cmd(args: argparse.Namespace) -> None:
    from .block18_measure import write_block18
    from .extended_universe import download_extended, instrument_status

    dl = download_extended()
    for symbol, info in (dl.get("assets") or {}).items():
        if info and info.get("ok"):
            print(f"{symbol}: ok {info.get('rows')} righe {info.get('first')} -> {info.get('last')} scaricato il {info.get('downloaded_at')}")
        else:
            print(f"{symbol}: NON SCARICATO - {(info or {}).get('error', 'errore non dichiarato')}")
    status = instrument_status()
    for row in status["instruments"]:
        print(row["symbol"], row["price"], row["last_date"], "vecchio" if row["stale"] else "aggiornato")
    payload = write_block18()
    print(f"misura: {payload['window']['start']} -> {payload['window']['end']}")
    for name, res in payload["full_universe_results"].items():
        print(name, res.get("total_return_pct"), res.get("max_drawdown_pct"))


def walkforward19_cmd(args: argparse.Namespace) -> None:
    from .block19_measure import walkforward_switch_enabled, write_block19

    payload = write_block19()
    res = payload["results"]
    for label, key in (("fissi", "fixed"), ("walk-forward", "walkforward"), ("cassa", "cash")):
        row = res[key]
        print(f"{label}: rendimento {row.get('total_return_pct')}% drawdown {row.get('max_drawdown_pct')}% "
              f"peggior mese {row.get('worst_month_pct')}% sharpe {row.get('sharpe')} operazioni {row.get('operations')}")
    print(f"walk-forward attivo: {payload['walkforward_active']} "
          f"(finestre vinte {payload['walkforward_beats_fixed_folds']}/{payload['windows']['folds']}, "
          f"vantaggio Sharpe {payload['pooled_sharpe_edge']})")
    print(f"interruttore: {walkforward_switch_enabled()}")
    print("registro: reports/block19-register.md")


def guardians_cmd(args: argparse.Namespace) -> None:
    import json

    from .guardians import render_guardians_text, run_guardians

    payload = run_guardians(alert=True)
    if getattr(args, "json", False):
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        print(render_guardians_text(payload))
    if payload["overall"] == "guasto":
        raise SystemExit(1)
    if payload["overall"] == "attenzione":
        raise SystemExit(2)


def profiles_cmd(args: argparse.Namespace) -> None:
    from .profiles import write_profiles

    payload = write_profiles()
    for name, data in payload["profiles"].items():
        print(f"{name}: return {data.get('total_return_pct')}% "
              f"maxdd {data.get('max_drawdown_pct')}% sharpe {data.get('sharpe')} "
              f"worst_month {data.get('worst_month_pct')}% pauses {data.get('forced_pauses')}")
    print("json: reports/block12_profiles.json")
    print("report: reports/block12-profiles.md")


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
    from .sqlite_health import check_sqlite, corrupt_message

    path = Path(db_path)
    health = check_sqlite(path)
    if not health["ok"]:
        if not path.exists():
            raise SystemExit(
                f"FILE NON TROVATO: {path}. Avvia prima il dry run, oppure indica "
                "il database giusto con --db."
            )
        raise SystemExit(corrupt_message(path, health["reason"]))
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


def agent_cmd(args: argparse.Namespace) -> None:
    """One agent cycle: read the world, write one proposal, print it."""
    from . import agent as agent_mod
    from . import session as session_mod

    config = agent_mod.AgentConfig(
        min_consensus=args.min_consensus,
        size_pct=args.size_pct,
    )
    try:
        proposal = agent_mod.propose(
            config=config,
            paused=session_mod.is_paused(),
            mode_state=_mode_state(),
        )
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc
    print(f"proposal #{proposal.id}: {proposal.action.upper()} {proposal.pair} [{proposal.strategy}]")
    print(f"status: {proposal.status}  consensus: {proposal.consensus}/{proposal.consensus_needed}")
    print(f"size: {proposal.size_pct}  price: {proposal.price}")
    print(f"reason: {proposal.reason}")
    for item in proposal.filters:
        mark = "PASS" if item.get("ok") else "STOP"
        print(f"  filter {item.get('name')}: {mark} - {item.get('reason')}")
    if proposal.memory_used:
        print(f"memory used: {', '.join(proposal.memory_used)}")
    print("No order was placed. Approve or reject it on the dashboard.")


def _mode_state():
    from .mode import mode_state

    return mode_state()


def mode_cmd(args: argparse.Namespace) -> None:
    from .mode import mark_dryrun_done, switch_mode
    from .mode import mode_state as _ms

    if getattr(args, "dryrun_done", False):
        print(f"dry-run registrato: {mark_dryrun_done()}")
    requested = getattr(args, "switch", None)
    if requested:
        result = switch_mode(str(requested), str(getattr(args, "confirm_text", "") or ""))
        print(result)
        raise SystemExit(0 if result.get("ok") else 1)
    state = _ms()
    data = state.to_dict()
    for key in ("mode", "is_live", "dry_run", "keys_loaded", "confirmation_ok", "dryrun_done", "can_go_live"):
        print(f"{key}: {data.get(key)}")
    for blocker in state.blockers():
        print(f"blocco: {blocker}")
    print(data.get("note", ""))


def _agent_action(args: argparse.Namespace) -> None:
    """Block 32: agent propose/list/approve/reject/log subcommands."""
    import json as _json

    from . import agent as agent_mod

    action = getattr(args, "agent_action", None)
    if action == "propose" or (action is None and getattr(args, "top", 0)):
        top = int(getattr(args, "top", 3) or 3)
        try:
            created = agent_mod.propose_from_scanner(top=top)
        except ValueError as exc:
            raise SystemExit(str(exc)) from exc
        if getattr(args, "json", False):
            print(_json.dumps([c.as_dict() for c in created], indent=2, default=str))
            return
        for proposal in created:
            expl = (proposal.decision_score or {}).get("explanation") or {}
            print(f"proposta #{proposal.id}: {proposal.action.upper()} {proposal.pair} [{proposal.status}]")
            print(f"  motivo: {proposal.reason}")
            for line in expl.get("scanner") or []:
                print(f"  scanner: {line}")
            for line in expl.get("news") or []:
                print(f"  notizie: {line}")
            if expl.get("proposal"):
                print(f"  proposta agente: {expl['proposal']}")
        print("Nessun ordine eseguito. Serve approvazione: agent approve <id> oppure pulsante in dashboard.")
        return
    if action == "list":
        data = agent_mod.log_export(limit=int(getattr(args, "limit", 20) or 20))
        if getattr(args, "json", False):
            print(_json.dumps(data, indent=2, default=str))
            return
        for row in (data.get("proposals") or [])[: int(getattr(args, "limit", 20) or 20)]:
            print(
                f"#{row.get('id')} {str(row.get('ts'))[:19]} {row.get('action')} "
                f"{row.get('pair')} [{row.get('status')}] {row.get('reason', '')[:110]}"
            )
        if not data.get("proposals"):
            print("nessuna proposta nel registro")
        return
    if action == "approve":
        agent_approve_cmd(args)  # type: ignore[arg-type]
        return
    if action == "reject":
        agent_reject_cmd(args)  # type: ignore[arg-type]
        return
    if action == "log":
        data = agent_mod.log_export(limit=int(getattr(args, "limit", 500) or 500))
        print(_json.dumps(data, indent=2, default=str))
        return
    agent_cmd(args)


def agent_report_cmd(args: argparse.Namespace) -> None:
    from . import agent as agent_mod

    result = agent_mod.write_agent_report(Path(args.out))
    summary = result["summary"]
    print(f"agent report: {result['path']}")
    print(f"proposals: {summary['total']}  approved: {summary['approved']}")
    print(f"rejected: {summary['rejected']}  blocked by risk: {summary['blocked_risk']}")
    print(f"below consensus: {summary['below_consensus']}  pending: {summary['pending']}")
    print(
        f"measured: {summary['measured']} ({summary['wins']} wins, {summary['losses']} losses) "
        f"total {summary['total_result_abs']:.2f} USD paper"
    )


def agent_approve_cmd(args: argparse.Namespace) -> None:
    from . import agent as agent_mod

    log = agent_mod.ProposalLog()
    try:
        decided = log.decide(args.id, True)
        if decided is None:
            raise SystemExit(f"proposal {args.id} not found")
        if decided.status != "approved":
            raise SystemExit(f"proposal {args.id} is {decided.status}, not pending")
    finally:
        log.close()
    result = agent_mod.execute_approved(args.id, mode_state=_mode_state())
    proposal = result.get("proposal") or {}
    status = proposal.get("status", "?")
    print(f"proposal {args.id}: {status} - {result.get('reason', '')}")


def agent_reject_cmd(args: argparse.Namespace) -> None:
    from . import agent as agent_mod

    log = agent_mod.ProposalLog()
    try:
        decided = log.decide(args.id, False, args.reason)
        if decided is None:
            raise SystemExit(f"proposal {args.id} not found")
    finally:
        log.close()
    print(f"proposal {args.id}: {decided.status} - {decided.reject_reason}")



def scan_cmd(args: argparse.Namespace) -> None:
    """Block 30: run the scanner (facts only), write reports/block30."""
    import time as _time

    from .scanner import REPORT_JSON, REPORT_MD, run_scan

    started = _time.monotonic()
    cached = bool(getattr(args, "cached", False) or args.no_refresh)
    rep = run_scan(market=args.market, min_volume=args.min_volume,
                   top=args.top, refresh=not cached, cached_only=cached)
    elapsed = _time.monotonic() - started
    from .files import atomic_write_json, atomic_write_text
    from .scanner import render_markdown

    rep = {**rep, "elapsed_s": round(elapsed, 2)}
    atomic_write_text(REPORT_MD, render_markdown(rep, elapsed))
    atomic_write_json(REPORT_JSON, rep)
    if args.json:
        print(json.dumps(rep, indent=2, default=str))
        return
    f = rep["filters"]
    print(
        f"scanner: {rep['assets_seen']} asset guardati, {len(rep['kept'])} nel punteggio, "
        f"{len(rep['stale'])} dato non aggiornato, {len(rep['missing'])} mancanti "
        f"({elapsed:.1f}s)"
    )
    print(
        f"filtri: tolti volume basso {f['removed_low_volume']} "
        f"({', '.join(f.get('removed_low_volume_assets') or []) or 'nessuno'}), "
        f"volume non disponibile tenuti {f['volume_not_measured_kept']} "
        f"({', '.join(f.get('volume_unavailable_assets') or []) or 'nessuno'}), "
        f"tolti volatilità alta {f['removed_high_volatility']}; "
        f"volume misurato per {f.get('volume_measured_count', 0)} asset"
    )
    tm = rep.get("timing") or {}
    if tm:
        print(f"tempi: rete {tm.get('refresh_s', 0)}s, calcolo {tm.get('compute_s', 0)}s, modo {tm.get('mode')}")
    for i, r in enumerate(rep["kept"][: args.top or 10], 1):
        print(
            f"{i}. {r['asset']} score={r.get('score')} mom3={r['mom3_pct']}% volrel={r.get('relative_volume')} "
            f"ma200={'sopra' if r['above_ma200'] else 'sotto'} vol={r['volatility_20d_pct']}% "
            f"data={r['data_at']}"
        )
    if rep["stale"]:
        print("dato non aggiornato: " + ", ".join(r["asset"] for r in rep["stale"]))
    print(f"json: {REPORT_JSON}")
    print(f"report: {REPORT_MD}")



def site_build_cmd(args) -> None:
    """Block 33: regenerate site/ from the real scanner report."""
    import json as _json

    from .site_generator import build_site

    result = build_site(
        scan_path=Path(args.scan) if getattr(args, "scan", None) else None,
        out_dir=Path(args.out) if getattr(args, "out", None) else None,
    )
    if getattr(args, "json", False):
        print(_json.dumps(result, ensure_ascii=False, indent=1, default=str))
    else:
        status = "dato non aggiornato" if result["stale"] else "ok"
        print(f"site-build: {status} files={len(result['files'])} total_bytes={result['total_bytes']} out={result['out_dir']}")

def doctor_cmd(args: argparse.Namespace) -> None:
    from .doctor import doctor

    if getattr(args, "json", False):
        import json

        from .health import health_report

        report = doctor(port=args.port)
        health = health_report()
        payload = {
            "checked_at": report["checked_at"],
            "ok": report["ok"],
            "warn": report["warn"],
            "fail": report["fail"],
            "environment_checks": report["checks"],
            "health": health,
        }
        print(json.dumps(payload, indent=2, ensure_ascii=False))
        return
    from .health import health_report, render_health_text

    result = doctor(port=args.port)
    print(result["table"])
    print()
    print(render_health_text(health_report()))
    print()
    print(f"failures: {result['fail']}, warnings: {result['warn']}")
    if result["fail"]:
        raise SystemExit(1)
    if result["warn"]:
        raise SystemExit(2)


def ci_cmd(args: argparse.Namespace) -> None:
    """The same checks as the GitHub CI workflow, in one local command."""
    import re
    import subprocess
    import sys

    python = sys.executable
    steps = [
        ("ruff", [python, "-m", "ruff", "check", "."]),
        ("tests + coverage", [python, "-m", "pytest", "-q"]),
    ]
    failed: list[str] = []
    test_summary: dict[str, Any] = {}
    for name, command in steps:
        print(f"== {name}: {' '.join(command)}", flush=True)
        if name == "tests + coverage":
            completed = subprocess.run(
                command, cwd=str(ROOT), check=False,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
            )
            out = completed.stdout or ""
            print(out, end="")
            m = re.search(r"(\d+) passed(?:, (\d+) skipped)?", out)
            if m:
                test_summary = {
                    "passed": int(m.group(1)),
                    "skipped": int(m.group(2) or 0),
                }
        else:
            completed = subprocess.run(command, cwd=str(ROOT), check=False)
        if completed.returncode != 0:
            failed.append(name)
            print(f"== {name}: FAILED (exit {completed.returncode})")
        else:
            print(f"== {name}: ok")
    if failed:
        print(f"ci: FAILED steps: {', '.join(failed)}")
        raise SystemExit(1)
    # Block 35 proof: the transparency panel reads this real count.
    if test_summary:
        payload = {
            "ok": True,
            "passed": test_summary["passed"],
            "skipped": test_summary["skipped"],
            "checked_at": datetime.now(UTC).isoformat(),
            "command": "nottra-quant ci",
        }
        (REPORTS / "last_ci.json").write_text(
            json.dumps(payload, indent=2) + chr(10), encoding="utf-8"
        )
        print(f"last_ci: {payload['passed']} passed, {payload['skipped']} skipped -> reports/last_ci.json")
    print("ci: all steps passed (same order as .github/workflows/ci.yml)")


def live_feed_cmd(args: argparse.Namespace) -> None:
    """Print live-feed ticks for a few seconds, then stop. For manual checks."""
    import time

    from .livefeed import LiveFeed

    feed = LiveFeed(args.url)
    feed.start()
    try:
        deadline = time.monotonic() + args.seconds
        last_seen = None
        while time.monotonic() < deadline:
            current = feed.status()
            key = (current["state"], current["received_at"], current["price"])
            if key != last_seen:
                last_seen = key
                if current["price"] is not None:
                    print(
                        f"{current['received_at']} price {current['price']} "
                        f"exchange {current['exchange_ts']} latency {current['latency_ms']} ms"
                    )
                else:
                    print(
                        f"state={current['state']} attempts={current['attempts']} "
                        f"next try in {current['next_delay_s']}s error={current['last_error']}"
                    )
            time.sleep(0.25)
    finally:
        feed.stop(timeout=2.0)
    print(f"final: {feed.status()['state']}")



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
    wf.add_argument("--strategies", default="", help="comma separated, default: the three study strategies")
    wf.add_argument("--out", default=str(REPORTS / "walkforward.json"))

    dec = sub.add_parser("decisions", help="print the decision log")
    dec.add_argument("--db", default=str(ROOT / "paper" / "decisions.sqlite"))
    dec.add_argument("--limit", type=int, default=20)

    learn_cmd = sub.add_parser("learn", help="calibrate the entry signal on past data")
    learn_cmd.add_argument("--start", default="2023-06-01")
    learn_cmd.add_argument("--end", default="2026-06-01")
    learn_cmd.add_argument("--train-days", type=int, default=270)
    learn_cmd.add_argument("--test-days", type=int, default=180)
    learn_cmd.add_argument("--folds", type=int, default=4)
    learn_cmd.add_argument(
        "--data-dir", default="", help="candle cache to read, default: the local download"
    )
    learn_cmd.add_argument("--out", default=str(REPORTS / "learning.json"))

    cmp_cmd = sub.add_parser("compare", help="compare strategies on the same folds")
    cmp_cmd.add_argument(
        "--results",
        default=",".join(
            str(REPORTS / name)
            for name in (
                "walkforward.json",
                "walkforward_regime.json",
                "walkforward_stake.json",
                "walkforward_freqai.json",
            )
        ),
    )
    cmp_cmd.add_argument("--out", default=str(REPORTS / "comparison.md"))

    wk = sub.add_parser("weekly", help="write the weekly paper review")
    wk.add_argument("--db", default=str(ROOT / "paper" / "decisions.sqlite"))
    wk.add_argument("--learning", default=str(REPORTS / "learning.json"))
    wk.add_argument("--walkforward", default=str(REPORTS / "walkforward.json"))
    wk.add_argument("--out", default=str(REPORTS / "weekly_report.md"))
    wk.add_argument("--days", type=int, default=7)
    wk.add_argument("--auto", action="store_true", help="Block 16: write reports/weekly-YYYY-WW.md from last full ISO week")

    risk_cmd = sub.add_parser("risk", help="print the capital protection status")
    risk_cmd.add_argument("--config", default=str(ROOT / "configs" / "protection.json"))
    risk_cmd.add_argument(
        "--state", default=str(ROOT / "paper" / "protection_state.json")
    )
    risk_cmd.add_argument("--json", action="store_true")

    resume_cmd = sub.add_parser("risk-resume", help="re-enable trading after the kill switch")
    resume_cmd.add_argument("--config", default=str(ROOT / "configs" / "protection.json"))
    resume_cmd.add_argument(
        "--state", default=str(ROOT / "paper" / "protection_state.json")
    )
    resume_cmd.add_argument("--note", default="", help="why trading is turned back on")

    reset_cmd = sub.add_parser("paper-reset", help="zero the halted paper protection state, traced")
    reset_cmd.add_argument("--config", default=str(ROOT / "configs" / "protection.json"))
    reset_cmd.add_argument("--state", default=str(ROOT / "paper" / "protection_state.json"))
    reset_cmd.add_argument("--pair", default="BTC/USDT")
    reset_cmd.add_argument("--note", default="explicit paper-reset from the operator")
    reset_cmd.add_argument("--json", action="store_true")

    sub.add_parser("market-events", help="measure the historical events on real candles")
    sub.add_parser("market-eval", help="measure regime/event/sentiment filters on the folds")
    sub.add_parser("trendh4-check", help="Block 7: TrendH4+regime per fold, out-of-sample, sensitivity")
    sub.add_parser("block8-compare", help="Block 8: every strategy, same procedure, honest table")
    sub.add_parser("multiasset", help="Block 9: multi-asset trend vs BTC buy & hold, same window")
    sub.add_parser("multiasset-risk", help="Block 10: risk-first variants of the multi-asset trend")
    fwd = sub.add_parser("forward-paper", help="Block 11: frozen risk parity in forward paper trading (monthly rebalance, daily JSONL)")
    fwd.add_argument("--log", default="")
    fwd.add_argument("--state", default="")
    live_measure = sub.add_parser("live-measure", help="record real websocket ticks and print latency stats")
    live_measure.add_argument("--ticks", type=int, default=20)
    live_measure.add_argument("--seconds", type=float, default=60.0)
    live_measure.add_argument("--url", default="wss://ws-feed.exchange.coinbase.com")
    sent_cmd = sub.add_parser("sentiment", help="print the declared news + Fear & Greed score")
    sent_cmd.add_argument("--json", action="store_true")
    notify_cmd = sub.add_parser("notify-test", help="Block 13: send a test phone alert via public ntfy.sh and measure arrival time")
    notify_cmd.add_argument("--log", default="")

    dash = sub.add_parser("dashboard", help="local dashboard on 127.0.0.1")
    dash.add_argument("--host", default="127.0.0.1")
    dash.add_argument("--port", type=int, default=8787)
    dash.add_argument(
        "--coinbase-url", default="https://api.exchange.coinbase.com/products/{pair}/ticker"
    )
    dash.add_argument("--no-open", action="store_true", help="do not open the browser")
    dash.add_argument("--no-live-feed", action="store_true", help="disable the live websocket feed")
    dash.add_argument(
        "--live-ws-url", default="wss://ws-feed.exchange.coinbase.com",
        help="public websocket endpoint for the live ticker feed",
    )

    doctor_cmd_parser = sub.add_parser("doctor", help="check Python, dependencies, disk, ports and network")
    doctor_cmd_parser.add_argument("--port", type=int, default=8787)
    doctor_cmd_parser.add_argument("--json", action="store_true", help="Block 16: print environment checks and system health as JSON")

    sub.add_parser("ci", help="run ruff and the test suite with coverage, like the CI workflow")

    live = sub.add_parser("live-feed", help="watch the live websocket feed for a few seconds")
    live.add_argument("--seconds", type=float, default=6.0)
    live.add_argument("--url", default="wss://ws-feed.exchange.coinbase.com")

    sup = sub.add_parser("supervisor", help="restart the dry run when it dies, with a ceiling")
    sup.add_argument("--once", action="store_true", help="one watch step, then exit")
    sup.add_argument("--status", action="store_true", help="print the supervisor state")
    sup.add_argument("--max-restarts", type=int, default=5)
    sup.add_argument("--interval", type=float, default=5.0)

    cc = sub.add_parser("compare-context", help="measure whether the context gate helps")
    cc.add_argument("--out", default=str(REPORTS / "comparison.md"))

    eh = sub.add_parser("equity-history", help="print the recorded equity history")
    lab = sub.add_parser(
        "strategies",
        help="run the whole strategy lab and write reports/strategy-lab.md",
    )
    lab.add_argument("--start", default="2023-06-01")
    lab.add_argument("--end", default="2026-06-01")
    lab.add_argument("--train-days", type=int, default=270)
    lab.add_argument("--test-days", type=int, default=180)
    lab.add_argument("--folds", type=int, default=4)
    sub.add_parser("lab", help="Block 26: strategy lab (writes reports/block26-lab.md)")
    sub.add_parser("data-sources", help="Block 27: probe data sources (Twelve Data, Finnhub, Yahoo, CoinGecko, Coinbase)")
    feeds_p = sub.add_parser("feeds", help="Block 43: three public exchange feeds (Binance, Coinbase, Kraken), read-only, no keys")
    feeds_p.add_argument("--symbols", default="BTC/USD,XRP/USD")
    feeds_p.add_argument("--json", action="store_true")
    scan_p = sub.add_parser("scan", help="Block 30: scanner fatti (trend, forza, volatilità) su tutti i mercati")
    scan_p.add_argument("--top", type=int, default=10)
    scan_p.add_argument("--market", default="tutti", choices=("crypto", "azioni", "tutti"))
    scan_p.add_argument("--min-volume", type=float, default=None)
    scan_p.add_argument("--cached", action="store_true", help="solo cache locale, niente rete (Block 31)")
    scan_p.add_argument("--no-refresh", action="store_true", help="usa solo la cache locale (alias di --cached)")
    scan_p.add_argument("--json", action="store_true")
    site_p = sub.add_parser("site-build", help="Block 33: build the public static site from the real scanner report")
    site_p.add_argument("--scan", default=None, help="path to the scanner JSON (default reports/block31.json)")
    site_p.add_argument("--out", default=None, help="output directory (default site/)")
    site_p.add_argument("--json", action="store_true")
    eh.add_argument("--window", default="all", choices=("24h", "7d", "all"))
    eh.add_argument("--json", action="store_true")

    pause_cmd = sub.add_parser("pause", help="stop opening new paper positions")
    pause_cmd.add_argument("--reason", default="")

    start_cmd = sub.add_parser("start", help="clear the pause and start the paper dry run")
    start_cmd.add_argument("--reason", default="")

    resume_cmd = sub.add_parser("resume", help="clear the pause without starting a process")
    resume_cmd.add_argument("--reason", default="")

    sub.add_parser("profiles", help="Block 12: three declared profiles, out of sample")
    sub.add_parser("extended-universe", help="Block 18: download declared ETF/stock daily data, measure out of sample")
    warriors = sub.add_parser("guardians", help="Block 20: six guardians (tasks, forward register, price, data, disk); ntfy once per fault per day")
    warriors.add_argument("--json", action="store_true", help="Block 20: print the guardian report as JSON for the dashboard")
    sub.add_parser("walkforward19", help="Block 19: honest walk-forward vs fixed params, register, switch")

    stop_cmd = sub.add_parser("stop", help="stop the paper dry run process")
    stop_cmd.add_argument("--reason", default="")

    sub.add_parser("restart", help="stop and start the paper dry run again")

    rep = sub.add_parser("report", help="build the report from the walk-forward results")
    rep.add_argument("--results", default=str(REPORTS / "walkforward.json"))
    rep.add_argument("--out-dir", default=str(REPORTS))

    trades = sub.add_parser("paper-trades", help="print the trades recorded by the Freqtrade dry run")
    trades.add_argument("--db", default=str(ROOT / "paper" / "trades.sqlite"))

    paper = sub.add_parser("paper-cycle", help="run the offline paper broker on cached candles")
    paper.add_argument("--state", default=str(ROOT / "paper" / "offline_state.json"))
    paper.add_argument("--last", type=int, default=2000)
    paper.add_argument("--show", type=int, default=10)

    agent_cmd_parser = sub.add_parser(
        "agent", help="Block 32: agent propose/list/approve/reject/log, or one BTC cycle"
    )
    agent_cmd_parser.add_argument("--min-consensus", type=int, default=2)
    agent_cmd_parser.add_argument("--size-pct", type=float, default=0.20)
    agent_cmd_parser.add_argument("--top", type=int, default=0, help="Block 32: propose from scanner top N")
    agent_cmd_parser.add_argument("--json", action="store_true", help="print the proposal as JSON")
    agent_subs = agent_cmd_parser.add_subparsers(
        dest="agent_action", metavar="{propose,list,approve,reject,log}"
    )
    _ap = agent_subs.add_parser(
        "propose", help="Block 32: propose for the top N scanner assets (news included)"
    )
    _ap.add_argument("--top", type=int, default=3)
    _ap.add_argument("--json", action="store_true")
    _al = agent_subs.add_parser("list", help="Block 32: list proposals")
    _al.add_argument("--limit", type=int, default=20)
    _al.add_argument("--json", action="store_true")
    _aa = agent_subs.add_parser("approve", help="Block 32: approve one proposal (paper)")
    _aa.add_argument("id", type=int)
    _ar = agent_subs.add_parser("reject", help="Block 32: reject one proposal")
    _ar.add_argument("id", type=int)
    _ar.add_argument("--reason", default="rifiutata alla riga di comando")
    _ag = agent_subs.add_parser("log", help="Block 32: export the decision log as JSON")
    _ag.add_argument("--json", action="store_true", help="print JSON (default too)")
    _ag.add_argument("--limit", type=int, default=500)

    agent_report = sub.add_parser("agent-report", help="write reports/agent.md from the proposal log")
    agent_report.add_argument("--out", default=str(REPORTS / "agent.md"))

    agent_approve = sub.add_parser(
        "agent-approve", help="approve one pending proposal and run it (paper or live gate)"
    )
    agent_approve.add_argument("id", type=int)

    agent_reject = sub.add_parser("agent-reject", help="reject one pending proposal with a reason")
    agent_reject.add_argument("id", type=int)
    agent_reject.add_argument("--reason", default="rejected at the command line")

    mode_parser = sub.add_parser("mode", help="Block 14: show paper/live gate state")
    mode_parser.add_argument("--switch", choices=("paper", "live"), default=None)
    mode_parser.add_argument("--confirm-text", default="")
    mode_parser.add_argument("--dryrun-done", action="store_true")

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
    elif args.command == "decisions":
        decisions(args)
    elif args.command == "learn":
        learn(args)
    elif args.command == "weekly":
        weekly(args)
    elif args.command == "compare":
        compare(args)
    elif args.command == "dashboard":
        dashboard(args)
    elif args.command == "doctor":
        doctor_cmd(args)
    elif args.command == "ci":
        ci_cmd(args)
    elif args.command == "live-feed":
        live_feed_cmd(args)
    elif args.command == "supervisor":
        supervisor(args)
    elif args.command == "compare-context":
        compare_context(args)
    elif args.command == "equity-history":
        equity_history_cmd(args)
    elif args.command == "strategies":
        strategies_cmd(args)
    elif args.command == "lab":
        lab26_cmd(args)
    elif args.command == "data-sources":
        data_sources_cmd(args)
    elif args.command == "feeds":
        feeds_cmd(args)
    elif args.command == "scan":
        scan_cmd(args)
    elif args.command == "site-build":
        site_build_cmd(args)
    elif args.command == "pause":
        session_pause(args)
    elif args.command == "start":
        session_start(args)
    elif args.command == "resume":
        session_resume(args)
    elif args.command == "extended-universe":
        extended_universe_cmd(args)
    elif args.command == "guardians":
        guardians_cmd(args)
    elif args.command == "walkforward19":
        walkforward19_cmd(args)
    elif args.command == "profiles":
        profiles_cmd(args)
    elif args.command == "stop":
        session_stop(args)
    elif args.command == "restart":
        session_restart(args)
    elif args.command == "risk":
        risk(args)
    elif args.command == "risk-resume":
        risk_resume(args)
    elif args.command == "paper-reset":
        paper_reset(args)
    elif args.command == "market-events":
        market_events_cmd(args)
    elif args.command == "market-eval":
        market_eval_cmd(args)
    elif args.command == "trendh4-check":
        trendh4_check_cmd(args)
    elif args.command == "block8-compare":
        block8_compare_cmd(args)
    elif args.command == "multiasset":
        multiasset_cmd(args)
    elif args.command == "multiasset-risk":
        multiasset_risk_cmd(args)
    elif args.command == "forward-paper":
        forward_paper_cmd(args)
    elif args.command == "live-measure":
        live_measure_cmd(args)
    elif args.command == "sentiment":
        sentiment_cmd(args)
    elif args.command == "notify-test":
        notify_test_cmd(args)
    elif args.command == "report":
        report(args)
    elif args.command == "paper-cycle":
        paper_cycle(args)
    elif args.command == "paper-trades":
        paper_trades(args.db)
    elif args.command == "agent":
        _agent_action(args)
    elif args.command == "agent-report":
        agent_report_cmd(args)
    elif args.command == "agent-approve":
        agent_approve_cmd(args)
    elif args.command == "agent-reject":
        agent_reject_cmd(args)
    elif args.command == "mode":
        mode_cmd(args)


def summary_command() -> None:
    print("strategies:", ", ".join(STRATEGIES))
    print("folds:", len(make_folds(datetime(2023, 6, 1), datetime(2026, 6, 1), 270, 180, 4)))
    print("results dir:", RESULTS_DIR)


if __name__ == "__main__":
    main()
