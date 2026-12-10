"""Trading costs used by every backtest, paper cycle and report.

0.1% commission per side is the assumption used in this study. It is a
favourable number: Coinbase Advanced taker fees are higher at low volume, so
the results are, if anything, too kind to the strategies.
Slippage is 0.05% per side. Freqtrade 2026.11 has no separate slippage field
for backtests: it fills at the next candle open, never at the signal close,
and its config schema says the ``fee`` value can simulate slippage. So the
engine fee is the sum, 0.15% per side, and the split stays reported here.
"""

FEE_RATE = 0.001
SLIPPAGE_PCT = 0.0005
ALL_IN_FEE = FEE_RATE + SLIPPAGE_PCT
START_BALANCE = 10_000.0
TIMEFRAME = "1h"
PAIRS = ["BTC/USDT", "ETH/USDT"]
