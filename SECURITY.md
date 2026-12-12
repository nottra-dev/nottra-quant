# Security

## What this project is — and is not

Nottra Quant is a **local simulator, paper by default** (Block 14: one
code path, `mode: paper | live`). Paper mode never places real orders.
Live mode is behind hard gates — handwritten confirmation file, API keys
only in the git-ignored `configs/live.local.json`, and a completed
dry-run — and refuses to start without all three. Real order sending has
not been collauded (no funded account here); the same protections, limits
and log apply in both modes. Read-only market data
(Coinbase candles/ticker/websocket, Kraken ticker as a reserve, the public
Fear & Greed index) needs no key. Keys, the dashboard token and the
confirmation file must never be committed (all git-ignored).

## Model

- The dashboard binds `127.0.0.1` only (`dashboard.py` refuses other hosts).
- Every write (approve/reject, limits, switches, pause/resume) requires the
  token in `paper/dashboard_token.txt`. The token is generated locally,
  stored under the git-ignored `paper/` folder, and must never be committed
  or shared.
- Agent proposals never execute by themselves: a person approves each one,
  and only then does the broker run it. In live, `execute_approved`
  re-checks the mode gate and the ProtectionGuard at execution time.
- State files under `paper/` are local runtime data. Treat a machine that
  contains them as trusted; anyone who can read the token can press the
  dashboard buttons.
- Dependencies are pinned in `requirements*.txt`. Freqtrade is pinned
  because results are version specific.

## Reporting a problem

Please **do not** open a public issue for a security problem. Instead,
contact the maintainer privately through GitHub (open a minimal issue
saying you have a security report and asking for a private channel, with no
details), or by email to the address on the GitHub profile. Include:

- what you found (endpoint, file, or flow) and how to reproduce it;
- the impact as you understand it (local-only abuse, token bypass, data
  corruption, …);
- whether public data sources are involved.

You will get an acknowledgement, and a fix or an explanation. Reports are
handled in the open once fixed, with credit unless you prefer anonymity.

## Out of scope

- Findings on the public exchanges' own systems (report them to the
  exchange).
- "The strategy lost paper money" — paper losses are measurements, not
  vulnerabilities. See the README's measured-results table.
- Anyone running the dashboard on a shared or exposed machine: the design
  assumes a single-user local machine.
