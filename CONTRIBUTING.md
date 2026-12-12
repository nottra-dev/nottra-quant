# Contributing

Thanks for looking. This is a small, local, paper-only project: the same
rules that keep it safe also keep contributions reviewable.

## Ground rules

- **Paper only.** No real orders, no API keys, no deposits. If a change
  needs an order path, it does not belong here.
- **Measured numbers only.** A number shown anywhere must come from data,
  a file, or a fetch — never invented, rounded into existence, or copied
  from a doc. "Non disponibile" is a valid value.
- **Local only.** The dashboard binds `127.0.0.1`. Writes need the token in
  `paper/dashboard_token.txt`. Do not commit `paper/` (it is git-ignored).
- **No lookahead.** Signal logic in `nottra_quant/signals.py` is pure: a
  truncated frame must give the same signals for the candles it keeps.
- **Atomic writes.** State files go through `nottra_quant/files.py`.

## Setup

```bash
./start.sh --skip-tests --skip-data   # venv + dependencies, no downloads
```

or manually: `python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt`.

## Before you open a pull request

Run the same checks CI runs, in one command:

```bash
nottra-quant ci
# ruff check .  +  pytest (with the 80% coverage gate from pyproject.toml)
```

Also run:

```bash
nottra-quant doctor   # environment table; every red row needs a fix line
```

CI (`.github/workflows/ci.yml`) additionally regenerates the report and
runs the smoke tool (`tools/ci_smoke.py`) on test data.

## Tests

- Add tests next to the behaviour you change (`tests/`). Network tests must
  use a local fake server (see `tests/test_livefeed_doctor.py`) or injected
  fixtures — never the real network in CI.
- A test that builds a synthetic market must say it is a test, in the
  docstring (see `tests/test_agent_approval_e2e.py`).
- Do not weaken an assertion to make a suite pass; fix the cause.

## Style

- Python 3.12–3.14, line length 100 (`ruff` enforces it).
- Dependencies are pinned in `requirements*.txt` with a comment saying why.
  Add one only with a reason a reviewer can check.
- Freqtrade stays pinned (`freqtrade==2026.11`): results are version
  specific.

## Reporting bugs

Open an issue with the command you ran, the `doctor` output, and what you
expected vs. what happened. For security problems see `SECURITY.md` —
please do not open a public issue for those.
