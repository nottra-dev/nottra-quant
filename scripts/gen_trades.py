"""Scarica trade reali da Kraken e salva reports/block58_trades.json."""
from __future__ import annotations

import argparse
from pathlib import Path

from nottra_quant.trades import fetch_trades, save_trades

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "reports" / "block58_trades.json"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--pair", default="XBTUSD")
    parser.add_argument("--max-trades", type=int, default=20000)
    parser.add_argument("--max-pages", type=int, default=100)
    args = parser.parse_args()
    trades, meta = fetch_trades(args.pair, max_trades=args.max_trades,
                               max_pages=args.max_pages)
    save_trades(str(OUT), trades, meta)
    print(f"pair={args.pair} count={meta['count']} pages={meta['pages']} "
          f"error={meta['error']} from={meta['coverage_from']} to={meta['coverage_to']}")


if __name__ == "__main__":
    main()
