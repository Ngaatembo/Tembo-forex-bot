"""
Resumable Dukascopy tick downloader -> H1 mid-price candles (FREE).

Source: https://datafeed.dukascopy.com/datafeed/<INST>/<YYYY>/<MM-1>/<DD>/<HH>h_ticks.bi5
Files are LZMA-alone compressed 20-byte big-endian tick records:
  >i (ms offset in hour)  i (ask, scaled int)  i (bid, scaled int)  f  f (volumes)
Scale: EURUSD/GBPUSD = 100000, USDJPY/XAUUSD = 1000.
Dukascopy throttles hard from some IPs (429/503 bursts observed 2026-12-12);
this script is therefore resumable (cached .bi5 files are skipped), polite
(0.5s delay, exponential backoff on 429/503), and safe to re-run any time:
  python scripts/download_dukascopy_h1.py --instrument EURUSD --start 2022-01-01 --end 2022-03-01
Output: research/h1_history/dukascopy_<INST>.csv (timestamp,open,high,low,close,avg_spread)
aggregated from tick mid-prices. Run inside the backend container or any
venv with lzma (stdlib). Personal research use; observe Dukascopy terms.
"""

from __future__ import annotations

import argparse
import csv
import io
import lzma
import struct
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

SCALE = {"EURUSD": 100000, "GBPUSD": 100000, "USDJPY": 1000, "XAUUSD": 1000}
CACHE = Path(__file__).resolve().parents[2] / "research" / "dukascopy_cache"
OUT = Path(__file__).resolve().parents[2] / "research" / "h1_history"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}


def fetch_hour(instrument: str, hour: datetime) -> bytes | None:
    cache = CACHE / instrument / f"{hour:%Y%m%d%H}.bi5"
    if cache.exists() and cache.stat().st_size > 1000:
        return cache.read_bytes()
    url = (f"https://datafeed.dukascopy.com/datafeed/{instrument}/"
           f"{hour:%Y}/{hour:%m-1:02d}/{hour:%d}/{hour:%H}h_ticks.bi5")
    # note: path month is zero-indexed by Dukascopy (00 = January) -> %m-1 above via f-string trick below
    url = (f"https://datafeed.dukascopy.com/datafeed/{instrument}/"
           f"{hour.year}/{hour.month - 1:02d}/{hour.day:02d}/{hour.hour:02d}h_ticks.bi5")
    for attempt in range(4):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = resp.read()
            if len(data) > 1000 and data[:1] == b"]":  # LZMA-alone stream marker
                cache.parent.mkdir(parents=True, exist_ok=True)
                cache.write_bytes(data)
                return data
            return None  # empty/error body -> no ticks that hour
        except Exception:
            if attempt == 3:
                return None
            time.sleep(2 ** attempt * 5 + 1)  # backoff on 429/503/NET errors
    return None


def aggregate_hour(data: bytes, instrument: str, hour: datetime):
    raw = lzma.decompress(data, format=lzma.FORMAT_ALONE)
    scale = SCALE[instrument]
    mids, spreads = [], []
    for off in range(0, len(raw) - 19, 20):
        _t, ask_i, bid_i, _av, _bv = struct.unpack_from(">iiiff", raw, off)
        if ask_i > 0 and bid_i > 0:
            ask, bid = ask_i / scale, bid_i / scale
            mids.append((ask + bid) / 2)
            spreads.append(ask - bid)
    if not mids:
        return None
    return {
        "timestamp": hour.replace(minute=0, second=0, microsecond=0).isoformat(),
        "open": mids[0], "high": max(mids), "low": min(mids), "close": mids[-1],
        "avg_spread": sum(spreads) / len(spreads), "ticks": len(mids),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--instrument", default="EURUSD")
    ap.add_argument("--start", required=True)
    ap.add_argument("--end", required=True)
    args = ap.parse_args()
    start = datetime.fromisoformat(args.start).replace(tzinfo=timezone.utc)
    end = datetime.fromisoformat(args.end).replace(tzinfo=timezone.utc)
    OUT.mkdir(parents=True, exist_ok=True)
    out_path = OUT / f"dukascopy_{args.instrument}.csv"
    rows = []
    hour, done = start, 0
    while hour < end:
        data = fetch_hour(args.instrument, hour)
        if data:
            row = aggregate_hour(data, args.instrument, hour)
            if row:
                rows.append(row)
        done += 1
        if done % 50 == 0:
            print(f"{done} hours scanned, {len(rows)} H1 bars", flush=True)
        time.sleep(0.5)
        hour += timedelta(hours=1)
    with out_path.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["timestamp", "open", "high", "low", "close", "avg_spread", "ticks"])
        w.writeheader()
        w.writerows(rows)
    print(f"Wrote {len(rows)} H1 bars -> {out_path}")


if __name__ == "__main__":
    main()
