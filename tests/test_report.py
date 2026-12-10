"""Report generation from a small, hand-made result set."""

import json
from datetime import UTC, datetime, timedelta

import pytest

from nottra_quant.report import build_report, buy_hold_total


def trade(day: int, profit: float, reason: str = "roi") -> dict:
    start = datetime(2023, 1, 1, tzinfo=UTC) + timedelta(days=day)
    return {
        "pair": "BTC/USDT",
        "open_date": start.isoformat(),
        "close_date": (start + timedelta(hours=8)).isoformat(),
        "open_rate": 100.0,
        "close_rate": 101.0,
        "amount": 0.2,
        "stake": 200.0,
        "fee_open": 0.001,
        "fee_close": 0.001,
        "profit_abs": profit,
        "profit_ratio": profit / 200.0,
        "exit_reason": reason,
        "enter_tag": "test",
        "leverage": 1.0,
    }


def metrics(trades: list[dict], start_balance: float) -> dict:
    return {
        "trades": len(trades),
        "wins": sum(1 for t in trades if t["profit_abs"] > 0),
        "losses": sum(1 for t in trades if t["profit_abs"] < 0),
        "win_rate": 0.5,
        "gross_profit": 30.0,
        "gross_loss": 10.0,
        "profit_factor": 3.0,
        "expectancy_abs": 10.0,
        "expectancy_pct": 0.05,
        "total_return_pct": 0.2,
        "final_balance": start_balance + 20,
        "max_drawdown_pct": 1.0,
        "sharpe": 1.5,
        "sortino": 2.0,
        "exposure_pct": 40.0,
        "avg_trade_duration_hours": 8.0,
        "buy_hold_return_pct": None,
    }


def results() -> dict:
    folds = []
    for index in range(2):
        start = datetime(2023, 1, 1, tzinfo=UTC) + timedelta(days=180 * index)
        end = start + timedelta(days=180)
        trades = [trade(180 * index + 5, 30.0), trade(180 * index + 9, -10.0)]
        folds.append(
            {
                "fold": index,
                "train_start": (start - timedelta(days=270)).isoformat(),
                "train_end": start.isoformat(),
                "test_start": start.isoformat(),
                "test_end": end.isoformat(),
                "selected_params": {"ema_fast": 50},
                "train_metrics": metrics(trades, 10000.0),
                "train_candidates": [],
                "test_metrics": metrics(trades, 10000.0),
                "test_trades": trades,
            }
        )
    return {
        "generated_at": "2024-01-01T00:00:00+00:00",
        "timeframe": "1h",
        "pairs": ["BTC/USDT"],
        "fee_rate": 0.001,
        "slippage_pct": 0.0005,
        "start_balance": 10000.0,
        "risk": {
            "stake_pct": 0.2,
            "stoploss_pct": 0.05,
            "takeprofit_pct": 0.1,
            "max_daily_loss_pct": 0.03,
            "max_weekly_loss_pct": 0.07,
        },
        "folds": folds,
        "buy_hold_by_fold": [10.0, -5.0],
        "strategies": {
            "TrendVol": {"folds": folds, "aggregate": metrics([], 10000.0), "final_balance": 10020},
        },
    }


def test_buy_hold_total_compounds():
    assert buy_hold_total(results()) == pytest.approx((1.10 * 0.95 - 1) * 100)


def test_report_files_are_written(tmp_path):
    source = tmp_path / "walkforward.json"
    source.write_text(json.dumps(results()), encoding="utf-8")
    integrity = tmp_path / "integrity.json"
    integrity.write_text(json.dumps({"ok": True, "files": [{"ok": True}]}), encoding="utf-8")
    paths = build_report(source, tmp_path / "out", integrity_path=integrity)
    for key in ["markdown", "html", "csv", "chart"]:
        assert paths[key].exists()
        assert paths[key].stat().st_size > 0
    text = paths["markdown"].read_text(encoding="utf-8")
    assert "Out-of-sample results" in text
    assert "4.50%" in text  # compounded buy & hold
    assert "Generated 2024-01-01" in text
    page = paths["html"].read_text(encoding="utf-8")
    assert "data:image/png;base64," in page
    csv_text = paths["csv"].read_text(encoding="utf-8")
    assert csv_text.count("\n") >= 4
