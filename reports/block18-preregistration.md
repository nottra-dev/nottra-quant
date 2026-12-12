# Block 18: declared before measuring

Written before the Block 18 numbers below were produced.

- Universe: the current crypto assets (BTC, ETH, SOL, BNB, XRP plus the
  Block 9 GOLD, SILVER, OIL, SP500) plus 8 liquid instruments declared in
  `configs/extended_universe.json`: SPY, QQQ, IWM, EFA, TLT, GLD, AAPL, MSFT.
  Each with its market and currency.
- Source: Yahoo Finance chart API (public, no key), daily closes, saved in
  `user_data/universe/<SYMBOL>.csv` with the download date in the manifest.
  A symbol that fails stays declared as failed; no price is invented.
- Profiles: unchanged from Block 12 (prudente cap 40% leverage 1.0;
  equilibrato no cap leverage 1.0; aggressivo cap 50% leverage 1.5).
- Window: same out-of-sample window as Block 12 (second half of the common
  window), same 0.15% cost per side. Crypto-only vs full universe.
- Limits: the existing protection limits apply to the enlarged universe
  unchanged (single asset, total exposure, leverage, daily loss, drawdown
  kill switch, data freshness). A test verifies the caps on the new universe.
- Limits of the data: stock data are daily, not intraday; watch timezone
  and US market closing hours. No return promise.
