"""
MT5 spread collector (host Windows, Python 3.12 venv in bridge/.venv).

Samples symbol_info_tick at 1 Hz for EURUSD/GBPUSD/USDJPY/XAUUSD, writes
one row per CHANGED tick to bridge/spread_data/spreads_YYYYMMDD.csv:
  ts_iso,symbol,bid,ask,spread
Tembo backend mounts this folder read-only and derives measured cost
tiers (median/p95) instead of assuming spreads. Demo-feed caveat: spreads
are MetaQuotes-Demo measured — re-measure on any funded broker feed.

Run: .venv\\Scripts\\python collect_spreads.py   (Ctrl+C to stop)
"""

import csv
import os
import time
from datetime import datetime, timezone
from pathlib import Path

import MetaTrader5 as mt5

SYMBOLS = ["EURUSD", "GBPUSD", "USDJPY", "XAUUSD"]
OUT = Path(__file__).parent / "spread_data"
PATH = os.environ.get("MT5_PATH", r"C:\Program Files\MetaTrader 5\terminal64.exe")


def main() -> None:
    if not mt5.initialize(PATH):
        raise SystemExit(f"MT5 initialize failed: {mt5.last_error()}")
    for s in SYMBOLS:
        mt5.symbol_select(s, True)
    OUT.mkdir(parents=True, exist_ok=True)
    last_tick_time: dict[str, int] = {}
    print(f"Collecting spreads for {SYMBOLS} -> {OUT}", flush=True)
    try:
        while True:
            now = datetime.now(timezone.utc)
            path = OUT / f"spreads_{now:%Y%m%d}.csv"
            new_file = not path.exists()
            with path.open("a", newline="") as fh:
                w = csv.writer(fh)
                if new_file:
                    w.writerow(["ts_iso", "symbol", "bid", "ask", "spread"])
                for sym in SYMBOLS:
                    tick = mt5.symbol_info_tick(sym)
                    if tick is None or int(tick.time) == last_tick_time.get(sym):
                        continue
                    last_tick_time[sym] = int(tick.time)
                    w.writerow([now.isoformat(), sym, tick.bid, tick.ask, round(float(tick.ask) - float(tick.bid), 6)])
                fh.flush()
            time.sleep(1.0)
    except KeyboardInterrupt:
        print("Collector stopped.")
    finally:
        mt5.shutdown()


if __name__ == "__main__":
    main()
