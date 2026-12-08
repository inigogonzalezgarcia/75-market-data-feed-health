"""Loading: the instruments each desk watches (instruments.csv), one row per instrument and day with what the feed did
in market hours (feed_stats.csv), the disconnections of the distribution servers (connections.csv), who reads each
instrument (usage.csv) and the review settings (settings.json). Forgiving column names. instruments.csv and
feed_stats.csv are required."""
from __future__ import annotations

import csv
import json
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime, time
from pathlib import Path

INSTRUMENT_ALIASES = {
    "code": ["Instrument", "RIC", "Ticker", "Security", "Item"],
    "source": ["Source", "Platform", "Vendor"],
    "service": ["Service", "ServiceName"],
    "desk": ["Desk", "Team"],
    "asset": ["Asset", "AssetClass", "Asset class"],
    "underlying": ["Underlying", "Same as", "Group"],
    "critical": ["Critical", "Pricing"],
    "hours": ["Hours", "MarketHours", "Market hours"],
    "stale_after": ["StaleAfterMin", "Stale after (min)"],
    "description": ["Description", "Name"],
}
STAT_ALIASES = {
    "date": ["Date", "Day"], "code": ["Instrument", "RIC", "Ticker", "Security", "Item"], "source": ["Source", "Platform", "Vendor"],
    "updates": ["Updates", "Ticks", "Messages"], "max_gap": ["MaxGapMin", "Max gap (min)", "MaxGap"],
    "frozen": ["FrozenMin", "Frozen (min)", "Unchanged (min)", "UnchangedMin"],
    "p50": ["P50Ms", "LatencyP50Ms", "p50 (ms)", "Latency p50"], "p99": ["P99Ms", "LatencyP99Ms", "p99 (ms)", "Latency p99"],
    "crossed": ["Crossed", "CrossedQuotes"], "status": ["Status", "State", "StreamState"],
}
CONNECTION_ALIASES = {
    "start": ["Start", "Time", "Down", "Timestamp"], "source": ["Source", "Platform"], "component": ["Component", "Server", "Host"],
    "seconds": ["DurationS", "Duration (s)", "Seconds", "Duration"], "event": ["Event", "Type"], "note": ["Note", "Message", "Detail"],
}
USAGE_ALIASES = {
    "code": ["Instrument", "RIC", "Ticker", "Security", "Item"], "source": ["Source", "Platform", "Vendor"], "desk": ["Desk", "Team"],
    "consumer": ["Consumer", "User", "Application", "App"], "reads": ["Reads30d", "Reads (30 days)", "Requests", "Reads"],
    "last": ["LastRead", "Last read", "LastRequest"],
}
FILES = {"instruments.csv": "Instruments", "feed_stats.csv": "Feed statistics", "connections.csv": "Disconnections", "usage.csv": "Usage"}


def _norm(s) -> str:
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"\s+", " ", s).strip()


def yes(v) -> bool:
    return _norm(v) in {"yes", "y", "true", "1", "x", "on", "critical"}


def parse_dt(v) -> datetime | None:
    s = str(v or "").strip().replace("Z", "")
    if "." in s and ("T" in s or ":" in s):
        s = s.split(".")[0]
    s = re.sub(r"[+-]\d\d:?\d\d$", "", s) if "T" in s else s
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M", "%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M", "%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            pass
    return None


def num(v) -> float | None:
    s = str(v or "").strip().replace(" ", "")
    if not s:
        return None
    if s.count(",") == 1 and "." not in s and not re.fullmatch(r"-?\d{1,3},\d{3}", s):
        s = s.replace(",", ".")     # '1,5' is a decimal comma; '1,240' is a thousands separator
    try:
        return float(s.replace(",", ""))
    except ValueError:
        return None


def source(v) -> str:
    """'LSEG', 'Refinitiv', 'RTDS', 'TREP', 'Elektron' -> 'LSEG'; 'Bloomberg', 'B-PIPE', 'BPIPE', 'Server API' -> 'Bloomberg'."""
    n = _norm(v)
    if any(k in n for k in ("bloomberg", "b-pipe", "bpipe", "server api", "blp")):
        return "Bloomberg"
    if any(k in n for k in ("lseg", "refinitiv", "rtds", "trep", "elektron", "reuters", "rdf")):
        return "LSEG"
    return str(v or "").strip() or "Unknown"


def hours(v, default: tuple[time, time]) -> tuple[time, time]:
    """'08:00-18:00' -> (08:00, 18:00); empty -> the default."""
    m = re.match(r"\s*(\d{1,2}):(\d\d)\s*[-–]\s*(\d{1,2}):(\d\d)", str(v or ""))
    return (time(int(m.group(1)), int(m.group(2))), time(int(m.group(3)), int(m.group(4)))) if m else default


@dataclass
class Instrument:
    code: str
    source: str
    service: str = ""
    desk: str = ""
    asset: str = ""
    underlying: str = ""
    critical: bool = False
    hours: tuple = (time(8, 0), time(18, 0))
    description: str = ""
    stale_after: float | None = None   # minutes without an update before it is stale; empty: stale_gap_min

    @property
    def key(self) -> tuple[str, str]:
        return (self.source, self.code)

    @property
    def label(self) -> str:
        return f"{self.code} ({self.description})" if self.description else self.code


@dataclass
class DayStat:
    day: date
    code: str
    source: str
    updates: int = 0
    max_gap: float = 0.0      # longest time without an update in market hours, minutes
    frozen: float = 0.0       # longest time in market hours with updates arriving but the same price, minutes
    p50: float | None = None  # latency from the exchange or contributor to the desk, milliseconds
    p99: float | None = None
    crossed: int = 0          # quotes with the bid above the ask
    status: str = "OK"        # OK, Stale, Not found, Not entitled

    @property
    def key(self) -> tuple[str, str]:
        return (self.source, self.code)


@dataclass
class Drop:
    start: datetime
    source: str
    component: str
    seconds: float
    event: str = "Disconnect"
    note: str = ""


@dataclass
class Use:
    code: str
    source: str
    desk: str
    consumer: str
    reads: int = 0
    last: datetime | None = None


@dataclass
class Settings:
    organisation: str = "Your organisation"
    review: datetime = field(default_factory=datetime.now)
    market_hours: str = "08:00-18:00"
    stale_gap_min: float = 10.0          # no update for this long in market hours
    frozen_amber_min: float = 30.0       # same price for this long while updates arrive
    frozen_red_min: float = 60.0         # on a critical instrument
    latency_p99_amber_ms: float = 250.0
    latency_p99_red_ms: float = 1000.0   # on a critical instrument
    latency_days: int = 2                # days above the limit before it is a finding
    latency_rise_pct: float = 50.0       # p50 of a service up this much from the start to the end of the period
    crossed_amber: int = 10              # crossed quotes in the period
    drops_red: int = 3                   # drops of one component in market hours in the period
    failover_s: float = 30.0             # an outage longer than this with no other component up means the desks lost data
    unused_days: int = 30
    components: dict = field(default_factory=dict)   # {"LSEG": ["ads-1", "ads-2"]}; empty: the ones in connections.csv
    score_amber: float = 95.0
    score_red: float = 90.0
    previous_score: float | None = None
    owners: dict = field(default_factory=lambda: {"market_data": "Market data team", "infra": "Infrastructure team", "desks": "Desk heads"})
    desk_owners: dict = field(default_factory=dict)

    @property
    def default_hours(self) -> tuple[time, time]:
        return hours(self.market_hours, (time(8, 0), time(18, 0)))


@dataclass
class Data:
    instruments: list[Instrument]
    stats: list[DayStat] = field(default_factory=list)
    drops: list[Drop] = field(default_factory=list)
    usage: list[Use] = field(default_factory=list)
    settings: Settings = field(default_factory=Settings)
    sources: dict = field(default_factory=dict)


def _read(path: Path) -> list[dict]:
    raw = path.read_bytes()
    text = raw.decode("utf-16") if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else raw.decode("utf-8-sig")
    lines = [ln for ln in text.splitlines() if not ln.startswith("#TYPE")]
    head = lines[0] if lines else ""
    delim = "," if head.count(",") >= head.count(";") else ";"
    return list(csv.DictReader(lines, delimiter=delim))


def _rows(path: Path, aliases: dict) -> list[dict]:
    rows = _read(path)
    fields = list(rows[0].keys()) if rows else []
    lower = {_norm(f): f for f in fields if f}
    pick = {}
    for k, names in aliases.items():
        for n in names:
            if _norm(n) in lower:
                pick[k] = lower[_norm(n)]
                break
    return [{k: str(r.get(col) or "").strip() for k, col in pick.items()} for r in rows]


def _settings(path: Path) -> Settings:
    s = Settings()
    if not path.exists():
        return s
    for k, v in json.loads(path.read_text(encoding="utf-8")).items():
        if k == "review":
            s.review = parse_dt(v) or s.review
        elif k == "owners" and isinstance(v, dict):
            s.owners.update(v)
        elif hasattr(s, k):
            setattr(s, k, v)
    return s


def status(v) -> str:
    n = _norm(v)
    if not n or n in ("ok", "open", "live", "realtime", "real-time"):
        return "OK"
    if "entitle" in n or "permission" in n or "not authorized" in n or "not authorised" in n:
        return "Not entitled"
    if "not found" in n or "notfound" in n or "invalid" in n or "unknown" in n:
        return "Not found"
    return "Stale" if "stale" in n or "suspect" in n or "closed" in n else str(v).strip()


def load(folder: Path) -> Data:
    folder = Path(folder)
    for need in ("instruments.csv", "feed_stats.csv"):
        if not (folder / need).exists():
            raise FileNotFoundError(f"{folder / need} not found: see docs/data-format.md")
    s = _settings(folder / "settings.json")
    d = Data(instruments=[], settings=s)
    for r in _rows(folder / "instruments.csv", INSTRUMENT_ALIASES):
        if r.get("code"):
            d.instruments.append(Instrument(r["code"], source(r.get("source")), r.get("service", ""), r.get("desk", ""), r.get("asset", ""),
                                            r.get("underlying", ""), yes(r.get("critical")), hours(r.get("hours"), s.default_hours), r.get("description", ""),
                                            num(r.get("stale_after"))))
    for r in _rows(folder / "feed_stats.csv", STAT_ALIASES):
        dt = parse_dt(r.get("date"))
        if dt and r.get("code"):
            d.stats.append(DayStat(dt.date(), r["code"], source(r.get("source")), int(num(r.get("updates")) or 0), num(r.get("max_gap")) or 0.0,
                                   num(r.get("frozen")) or 0.0, num(r.get("p50")), num(r.get("p99")), int(num(r.get("crossed")) or 0), status(r.get("status"))))
    d.sources = {"instruments.csv": len(d.instruments), "feed_stats.csv": len(d.stats)}
    f = folder / "connections.csv"
    if f.exists():
        for r in _rows(f, CONNECTION_ALIASES):
            dt = parse_dt(r.get("start"))
            if dt and r.get("component"):
                d.drops.append(Drop(dt, source(r.get("source")), r["component"], num(r.get("seconds")) or 0.0, r.get("event") or "Disconnect", r.get("note", "")))
        d.sources["connections.csv"] = len(d.drops)
    f = folder / "usage.csv"
    if f.exists():
        for r in _rows(f, USAGE_ALIASES):
            if r.get("code"):
                d.usage.append(Use(r["code"], source(r.get("source")), r.get("desk", ""), r.get("consumer", ""), int(num(r.get("reads")) or 0), parse_dt(r.get("last"))))
        d.sources["usage.csv"] = len(d.usage)
    return d
