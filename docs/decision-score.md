# How the decision score works

One score joins four measured factors into a single number in [-1, +1].
It describes conditions now. It never claims to predict the future, and
no return is promised.

## The four factors

| Factor | Source (all measured, read-only) | What it says |
| --- | --- | --- |
| Regime | `regime.py` on the BTC candles in the local cache | Calm or unstable market right now |
| News | RSS headlines (CoinDesk / Cointelegraph) with timestamps, scored in `sentiment.py` / `context.py` | Tone of recent headlines |
| Sentiment | Fear & Greed index (api.alternative.me, public) | Market fear/greed now |
| Risk parity | `forward.py` / `multiasset_risk.py` on the paper data itself | How the frozen risk-parity configuration is positioned now |

## Missing factors

A factor that cannot be read is declared "non disponibile"
(unavailable) — in the score, in `propose()`, and on the dashboard.
A missing factor never blocks a proposal and is never filled with an
invented number. From Block 13, `propose()` uses `current_sentiment()`
(cache 300 s, RSS + Fear & Greed) and `forward_weights()` on the same
paper data, so the score on a proposal is the same score the dashboard
shows. The dashboard banner states the same rule: this system does not
predict the future; all trading is simulated.

## What the score does not do

- It does not open trades by itself. The agent proposes; a person
  approves each proposal; only then does the broker run it.
- It does not override the protections. The ProtectionGuard checks run
  after the signals, in paper and in live, and can only stop or reduce.
- It is not a forecast. A high score describes calm, positive-tone
  conditions now; the measured tables in `../README.md` show that no
  tested strategy beats buy-and-hold after costs on the studied data.

## Where to verify

- Code: `nottra_quant/agent.py` (score + filters), `nottra_quant/sentiment.py`,
  `nottra_quant/context.py`, `nottra_quant/regime.py`.
- Tests: `tests/test_block12.py` (score in [-1, +1], missing factors
  declared), `tests/test_block13.py` (live factors in `propose()`).
- Numbers: `reports/block12-profiles.md`, `reports/strategy-lab.md`.
