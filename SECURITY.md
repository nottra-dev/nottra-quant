# Security

## What this project is — and is not

Nottra Quant is a **local paper-trading simulator**. It never places real
orders, holds no exchange keys or deposits, and reads only public,
read-only market-data endpoints (Coinbase candles/ticker/websocket,
Kraken ticker as a reserve, the public Fear & Greed index). There is no
live-trading code path to secure — but the local dashboard and its state
files still deserve care.

## Model

- The dashboard binds `127.0.0.1` only (`dashboard.py` refuses other hosts).
- Every write (approve/reject, limits, switches, pause/resume) requires the
  token in `paper/dashboard_token.txt`. The token is generated locally,
  stored under the git-ignored `paper/` folder, and must never be committed
  or shared.
- Agent proposals never execute by themselves: a person approves each one,
  and only then does the paper broker run it.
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
