"""Generate reports/live_intraday.json from the Kraken public OHLC API."""
from pathlib import Path

from nottra_quant.live_intraday import write_live_json

OUT = Path(__file__).resolve().parents[1] / "reports" / "live_intraday.json"


def main() -> None:
    path = write_live_json(OUT)
    print(path)


if __name__ == "__main__":
    main()
