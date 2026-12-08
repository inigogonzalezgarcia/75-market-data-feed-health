"""From ticks to feed_stats.csv: reads a capture of every update the desks received (time, instrument, source, bid, ask,
last, latency, status), from whatever already records them, and writes one row per instrument and day with what the
feed did in market hours. Only the market hours of each instrument count."""
from __future__ import annotations

import csv
import math
from collections import defaultdict
from datetime import datetime, time
from pathlib import Path

from .model import _rows, hours, num, parse_dt, source, status

TICK_ALIASES = {
    "time": ["Time", "Timestamp", "ReceivedAt", "DateTime"], "code": ["Instrument", "RIC", "Ticker", "Security", "Item"],
    "source": ["Source", "Platform", "Vendor"], "bid": ["Bid", "BID"], "ask": ["Ask", "ASK", "Offer"], "last": ["Last", "TRDPRC_1", "LAST_PRICE", "Price", "Value"],
    "latency": ["LatencyMs", "Latency (ms)", "Latency"], "status": ["Status", "State", "StreamState"],
}
HEADER = ["Date", "Instrument", "Source", "Updates", "MaxGapMin", "FrozenMin", "P50Ms", "P99Ms", "Crossed", "Status"]


def percentile(xs: list[float], p: float) -> float | None:
    """Nearest-rank percentile."""
    if not xs:
        return None
    xs = sorted(xs)
    return xs[max(0, math.ceil(p / 100 * len(xs)) - 1)]


def day_stats(ticks: list[tuple], open_: datetime, close: datetime) -> dict:
    """ticks: (time, bid, ask, last, latency_ms, status), sorted by time, for one instrument and day."""
    inside = [t for t in ticks if open_ <= t[0] <= close]
    times = [open_] + [t[0] for t in inside] + [close]
    gap = max((b - a).total_seconds() for a, b in zip(times, times[1:])) / 60
    frozen, run_start, run_n, price = 0.0, None, 0, None
    for t in inside:
        p = (t[1], t[2], t[3])
        if p == price:
            run_n += 1
            if run_n >= 2:
                frozen = max(frozen, (t[0] - run_start).total_seconds() / 60)
        else:
            if run_start is not None and run_n >= 2:
                frozen = max(frozen, (t[0] - run_start).total_seconds() / 60)
            run_start, run_n, price = t[0], 1, p
    lat = [t[4] for t in inside if t[4] is not None]
    crossed = sum(1 for t in inside if t[1] is not None and t[2] is not None and t[1] > t[2])
    states = [t[5] for t in ticks if t[5]]
    return {"Updates": len(inside), "MaxGapMin": round(gap, 1), "FrozenMin": round(frozen, 1), "P50Ms": percentile(lat, 50), "P99Ms": percentile(lat, 99),
            "Crossed": crossed, "Status": status(states[-1]) if states else "OK"}


def convert(ticks_csv: Path, out_csv: Path, instruments_csv: Path | None = None, market_hours: str = "08:00-18:00") -> int:
    default = hours(market_hours, (time(8, 0), time(18, 0)))
    own = {}
    if instruments_csv and Path(instruments_csv).exists():
        from .model import INSTRUMENT_ALIASES
        for r in _rows(Path(instruments_csv), INSTRUMENT_ALIASES):
            if r.get("code"):
                own[(source(r.get("source")), r["code"])] = hours(r.get("hours"), default)
    groups = defaultdict(list)
    for r in _rows(Path(ticks_csv), TICK_ALIASES):
        t = parse_dt(r.get("time"))
        if t and r.get("code"):
            groups[(t.date(), source(r.get("source")), r["code"])].append((t, num(r.get("bid")), num(r.get("ask")), num(r.get("last")),
                                                                            num(r.get("latency")), r.get("status", "")))
    rows = []
    for (day, src, code), ticks in sorted(groups.items()):
        h = own.get((src, code), default)
        st = day_stats(sorted(ticks, key=lambda t: t[0]), datetime.combine(day, h[0]), datetime.combine(day, h[1]))
        rows.append({"Date": day.isoformat(), "Instrument": code, "Source": src, **{k: ("" if v is None else v) for k, v in st.items()}})
    with open(out_csv, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=HEADER, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    return len(rows)
