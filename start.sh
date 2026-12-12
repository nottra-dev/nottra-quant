#!/usr/bin/env bash
# Nottra Quant — one-command setup for Linux and macOS.
#
# What it does, in order (each step is printed, and safe to re-run):
#   1. finds Python 3.12–3.14 (python3, then python)
#   2. creates .venv if missing and installs requirements-dev.txt into it
#   3. checks the environment (doctor)
#   4. downloads the public Coinbase candles into the local cache
#   5. runs the test suite (ruff + pytest with coverage) — stops if red
#   6. opens the local dashboard on 127.0.0.1:8787
#
# Options:
#   --skip-tests    do not run the suite (step 5)
#   --skip-data     do not download candles (step 4)
#   --port 8900     dashboard port (default 8787)
#   --no-open       do not open the browser
#
# Nothing here touches real money: the bot is paper trading only, and every
# dashboard write needs the local token in paper/dashboard_token.txt.

set -euo pipefail
cd "$(dirname "$0")"

SKIP_TESTS=0
SKIP_DATA=0
PORT=8787
OPEN_BROWSER=1
for arg in "$@"; do
  case "$arg" in
    --skip-tests) SKIP_TESTS=1 ;;
    --skip-data) SKIP_DATA=1 ;;
    --no-open) OPEN_BROWSER=0 ;;
    --port) echo "use --port=8900 form" >&2; exit 2 ;;
    --port=*) PORT="${arg#--port=}" ;;
    *) echo "unknown option: $arg (try --skip-tests --skip-data --port=8900 --no-open)" >&2; exit 2 ;;
  esac
done

say() { printf '\n==> %s\n' "$*"; }
die() { printf '\nERROR: %s\n' "$*" >&2; exit 1; }

say "Checking Python"
# NOTTRA_PYTHON lets the caller name the interpreter (CI, containers, and
# machines where the system python3 has no venv support).
PYTHON="${NOTTRA_PYTHON:-}"
if [ -n "$PYTHON" ]; then
  [ -x "$PYTHON" ] || die "NOTTRA_PYTHON=$PYTHON is not executable"
else
  for candidate in python3 python; do
    if command -v "$candidate" >/dev/null 2>&1; then
      PYTHON="$candidate"
      break
    fi
  done
fi
[ -n "$PYTHON" ] || die "no python3 or python found on PATH. Install Python 3.13 from python.org or your package manager, then re-run ./start.sh"
VERSION="$("$PYTHON" -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')"
"$PYTHON" -c 'import sys; raise SystemExit(0 if (3,12) <= sys.version_info[:2] < (3,15) else 1)' \
  || die "Python $VERSION is not supported (need 3.12 to under 3.15). Install Python 3.13 and re-run."
echo "    using: $PYTHON ($("$PYTHON" --version 2>&1))"

say "Creating the virtual environment (.venv)"
PY="$PYTHON"
if [ ! -x .venv/bin/python ]; then
  rm -rf .venv
  if "$PYTHON" -m venv .venv 2>/tmp/nottra-venv-error.log; then
    PY=.venv/bin/python
    echo "    created .venv"
  elif "$PYTHON" -m venv --without-pip .venv 2>/tmp/nottra-venv-error.log && .venv/bin/python -m pip --version >/dev/null 2>&1; then
    PY=.venv/bin/python
    echo "    created .venv (--without-pip; pip already available)"
  elif "$PYTHON" -m venv --without-pip .venv 2>/tmp/nottra-venv-error.log && "$PYTHON" -c "import urllib.request; urllib.request.urlretrieve('https://bootstrap.pypa.io/get-pip.py', '/tmp/nottra-get-pip.py')" && .venv/bin/python /tmp/nottra-get-pip.py --quiet 2>/tmp/nottra-venv-error.log; then
    PY=.venv/bin/python
    echo "    created .venv (pip bootstrapped via get-pip.py)"
  else
    die "could not create .venv. On Debian/Ubuntu run: sudo apt install python3-venv (or python3.13-venv matching your python3), then re-run ./start.sh. Details: $(cat /tmp/nottra-venv-error.log 2>/dev/null | head -3)"
  fi
elif [ -x .venv/bin/python ]; then
  PY=.venv/bin/python
fi
echo "    python: $($PY --version 2>&1)"

say "Installing dependencies (requirements-dev.txt)"
# --no-cache-dir: a fresh clone has no pip cache to reuse anyway, and this
# keeps the install reproducible across machines.
"$PY" -m pip install --no-cache-dir -r requirements-dev.txt

say "Checking the environment (doctor)"
"$PY" -m nottra_quant.cli doctor --port "$PORT" || echo "    doctor found problems above — fix them, then re-run; continuing so you can read the table."

if [ "$SKIP_DATA" -eq 0 ]; then
  say "Downloading public candles (Coinbase, no key) into user_data/data/coinbase"
  "$PY" -m nottra_quant.cli data || echo "    download failed (network?) — the dashboard and research can run without the cache; re-run ./start.sh when online."
else
  say "Skipping the candle download (--skip-data)"
fi

if [ "$SKIP_TESTS" -eq 0 ]; then
  say "Running the checks (ruff + pytest with coverage) — same as the CI workflow"
  "$PY" -m nottra_quant.cli ci || die "the checks failed; the dashboard was NOT started. Fix the failures above and re-run ./start.sh"
else
  say "Skipping the test suite (--skip-tests)"
fi

say "Starting the dashboard at http://127.0.0.1:$PORT/ (Ctrl+C to stop)"
if [ "$OPEN_BROWSER" -eq 1 ]; then
  "$PY" -m nottra_quant.cli dashboard --port "$PORT"
else
  "$PY" -m nottra_quant.cli dashboard --port "$PORT" --no-open
fi
