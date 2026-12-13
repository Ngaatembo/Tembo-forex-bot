"""
Fetch free 2-year H1 history from Yahoo's chart API (no key) into
research/h1_history/<instrument>.csv.

Symbols: EURUSD=X, GBPUSD=X, GC=F (COMEX gold futures as XAU/USD proxy —
futures/spot basis differs; documented in every downstream report).
Yahoo intraday history is capped at ~2 years per symbol; that is still
~12x deeper than Deriv's latest-window feed. Personal/research use only;
do not redistribute this data.
"""

from __future__ import annotations

import csv
import json
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

SYMBOLS = {
    "EUR/USD": "EURUSD=X",
    "GBP/USD": "GBPUSD=X",
    "USD/JPY": "USDJPY=X",
    "XAU/USD": "GC=F",  # proxy: gold futures, not spot XAU/USD
}
OUT_DIR = Path(__file__).resolve().parents[2] / "research" / "h1_history"


def fetch(symbol: str) -> dict:
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?range=2y&interval=60m"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.loads(resp.read())


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for instrument, symbol in SYMBOLS.items():
        data = fetch(symbol)
        result = (data.get("chart") or {}).get("result")
        if not result:
            print(f"{instrument} ({symbol}): FAILED {(data.get('chart') or {}).get('error')}")
            continue
        res = result[0]
        ts = res.get("timestamp") or []
        q = res["indicators"]["quote"][0]
        path = OUT_DIR / f"{instrument.replace('/', '')}.csv"
        rows = 0
        with path.open("w", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["timestamp", "open", "high", "low", "close", "volume"])
            for i, t in enumerate(ts):
                o, h, l, c = q["open"][i], q["high"][i], q["low"][i], q["close"][i]
                if o is None or c is None:
                    continue
                w.writerow([datetime.fromtimestamp(t, tz=timezone.utc).isoformat(), o, h, l, c, q["volume"][i] or ""])
                rows += 1
        print(f"{instrument} ({symbol}): {rows} H1 bars -> {path}")
        time.sleep(2)


if __name__ == "__main__":
    main()
