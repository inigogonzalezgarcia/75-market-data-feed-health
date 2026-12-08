"""The review. First the prices the desks see: frozen prices (updates keep arriving with the same price), stale prices
(no update for too long in market hours), instruments that no longer publish or are not entitled, and crossed quotes.
Then latency: instruments above the limit, and services whose latency is rising. Then the distribution servers:
drops in market hours, drops that left the desks without data because nothing took over, and sources with a single
server. Then the subscriptions nobody reads, desk by desk, and the same data bought twice. Each finding has a
severity, an owner and a due date; a score; decisions."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta
from statistics import mean

from .model import Data, Instrument

AREAS = {"prices": "Frozen and stale prices", "latency": "Latency", "connections": "Disconnections", "subscriptions": "Unused subscriptions"}
SEV = {"RED": 0, "AMBER": 1}


@dataclass
class Finding:
    code: str
    severity: str
    area: str
    subject: str
    text: str
    owner: str = ""
    due: datetime | None = None
    action: str = ""


@dataclass
class Review:
    findings: list[Finding] = field(default_factory=list)
    instruments: list[dict] = field(default_factory=list)
    components: list[dict] = field(default_factory=list)
    desks: list[dict] = field(default_factory=list)
    decisions: list[dict] = field(default_factory=list)
    score: float = 0.0
    status: str = "GREEN"
    clean: int = 0
    total: int = 0
    days: list = field(default_factory=list)


def pl(n: float, word: str, plural: str | None = None) -> str:
    return f"{n:g} {word if n == 1 else plural or word + 's'}"


def _list(xs, n: int = 6) -> str:
    xs = list(xs)
    return ", ".join(xs[:n]) + (f" and {len(xs) - n} more" if len(xs) > n else "")


def pct(a: float, b: float) -> float:
    return round(100 * a / b, 1) if b else 0.0


def workday(x: datetime) -> datetime:
    while x.weekday() >= 5:
        x += timedelta(days=1)
    return x


def mins(m: float) -> str:
    m = round(m)
    return f"{m} min" if m < 120 else f"{m // 60} h {m % 60:02d} min"


def in_hours(t: datetime, h: tuple) -> bool:
    return t.weekday() < 5 and h[0] <= t.time() <= h[1]


def review(d: Data) -> Review:
    s, own = d.settings, d.settings.owners
    rv = Review()
    today = s.review.date()
    inst = {i.key: i for i in d.instruments}
    stats = defaultdict(list)
    for x in d.stats:
        if x.key in inst:
            stats[x.key].append(x)
    for v in stats.values():
        v.sort(key=lambda x: x.day)
    rv.days = sorted({x.day for x in d.stats})
    bad = defaultdict(set)

    def add(f: Finding, keys=(), days: int | None = None):
        f.due = workday(datetime.combine(today + timedelta(days=days if days is not None else 1 if f.severity == "RED" else 7), time(17, 0)))
        rv.findings.append(f)
        for k in keys:
            bad[k].add(f.code)

    def desk_owner(desk: str) -> str:
        return s.desk_owners.get(desk) or own["desks"]

    def crit(i: Instrument) -> str:
        return ", critical" if i.critical else ""

    # --- prices
    for i in d.instruments:
        xs = stats.get(i.key, [])
        live = [x for x in xs if x.status == "OK"]
        fz = [x for x in live if x.frozen >= s.frozen_amber_min]
        if fz:
            w = max(fz, key=lambda x: x.frozen)
            red = i.critical and w.frozen >= s.frozen_red_min
            add(Finding("PRICE-FROZEN", "RED" if red else "AMBER", "prices", i.code,
                        f"{i.label}, {i.source} {i.service}, {i.desk}{crit(i)}: the same price for {mins(w.frozen)} on {w.day:%a %d %b} while {w.updates:,} updates "
                        f"kept arriving" + (f"; also on {_list(f'{x.day:%a %d %b} ({mins(x.frozen)})' for x in fz if x is not w)}" if len(fz) > 1 else "")
                        + ": a screen that looks live with an old price",
                        own["market_data"], None, "Check the price against the other source or the contributor, find out whether the contributor stopped "
                        "updating or the record is being refreshed with old values, and alert on unchanged prices in market hours, not only on missing updates"), [i.key])
        limit = i.stale_after or s.stale_gap_min
        st = [x for x in live if x.updates and x.max_gap >= limit]
        if st:
            w = max(st, key=lambda x: x.max_gap)
            add(Finding("PRICE-STALE", "RED" if i.critical else "AMBER", "prices", i.code,
                        f"{i.label}, {i.source} {i.service}, {i.desk}{crit(i)}: no update for {mins(w.max_gap)} in market hours on {w.day:%a %d %b}"
                        + (f", and over {mins(limit)} on {pl(len(st) - 1, 'more day')}" if len(st) > 1 else "") + f" (the limit is {mins(limit)})",
                        own["market_data"], None, "Look at the gaps in the feed handler log; if the instrument is illiquid, set its own limit "
                        "(StaleAfterMin) so the alert means something"), [i.key])
        if xs and xs[-1].status in ("Not found", "Not entitled"):
            since = xs[-1].day
            for x in reversed(xs):
                if x.status != xs[-1].status:
                    break
                since = x.day
            ent = xs[-1].status == "Not entitled"
            add(Finding("PRICE-NOTFOUND", "RED" if i.critical else "AMBER", "prices", i.code,
                        f"{i.label}, {i.source} {i.service}, {i.desk}{crit(i)}: '{xs[-1].status}' since {since:%a %d %b}"
                        + (": the account that reads it lost the entitlement" if ent else ": the instrument no longer publishes (matured, rolled or withdrawn) "
                           "and the desk's sheets and the pricer still ask for it"),
                        own["market_data"] if ent else desk_owner(i.desk), None,
                        "Restore the entitlement in DACS or EMRS, or remove the instrument from the application that asks for it" if ent else
                        "Replace it with the instrument that took its place in the pricer, the sheets and this watch list, and remove the old one"), [i.key], 2)
        cr = sum(x.crossed for x in xs)
        if cr >= s.crossed_amber:
            add(Finding("PRICE-CROSSED", "AMBER", "prices", i.code, f"{i.label}, {i.source}, {i.desk}: {cr} quotes in the period with the bid above the ask",
                        own["market_data"], None, "Find out which contributor sends them and ask the desk whether to take that contributor out of the composite"), [i.key])

    # --- latency
    groups = defaultdict(lambda: {"RED": [], "AMBER": []})
    for i in d.instruments:
        xs = [x for x in stats.get(i.key, []) if x.p99 is not None]
        over_red = [x for x in xs if x.p99 > s.latency_p99_red_ms]
        over = [x for x in xs if x.p99 > s.latency_p99_amber_ms]
        if i.critical and len(over_red) >= s.latency_days:
            groups[(i.source, i.service)]["RED"].append((i, max(x.p99 for x in over_red), len(over_red)))
        elif len(over) >= s.latency_days:
            groups[(i.source, i.service)]["AMBER"].append((i, max(x.p99 for x in over), len(over)))
    for (src, svc), g in sorted(groups.items()):
        for sev in ("RED", "AMBER"):
            xs = sorted(g[sev], key=lambda t: -t[1])
            if not xs:
                continue
            limit = s.latency_p99_red_ms if sev == "RED" else s.latency_p99_amber_ms
            add(Finding("LAT-HIGH", sev, "latency", f"{src} {svc}".strip(),
                        f"{pl(len(xs), 'instrument')}{' (critical)' if sev == 'RED' else ''} with a p99 latency over {limit:,g} ms on {s.latency_days} days or more: "
                        + _list(f"{i.code} {i.desk} {p:,.0f} ms on {pl(n, 'day')}" for i, p, n in xs),
                        own["market_data"], None, "Compare the latency at the distribution server with the latency at the desk: if the server is already late, "
                        "look at the line and the vendor; if not, at the application and the desktop"), [i.key for i, _, _ in xs])
    if len(rv.days) >= 2 * s.latency_days:
        first, last = set(rv.days[:s.latency_days]), set(rv.days[-s.latency_days:])
        per = defaultdict(lambda: ([], []))
        for i in d.instruments:
            for x in stats.get(i.key, []):
                if x.p50 is not None:
                    if x.day in first:
                        per[(i.source, i.service)][0].append(x.p50)
                    elif x.day in last:
                        per[(i.source, i.service)][1].append(x.p50)
        for (src, svc), (a, b) in sorted(per.items()):
            if a and b and mean(a) > 0 and (mean(b) / mean(a) - 1) * 100 >= s.latency_rise_pct:
                add(Finding("LAT-RISING", "AMBER", "latency", f"{src} {svc}".strip(),
                            f"Median latency of the service up {round((mean(b) / mean(a) - 1) * 100)} %: {mean(a):,.0f} ms on {rv.days[0]:%a %d %b}"
                            f"{'' if s.latency_days == 1 else ' and the next day'}, {mean(b):,.0f} ms on the last {pl(s.latency_days, 'day')}",
                            own["infra"], None, "Look at what changed on the distribution servers and the line in those days (a failover, a restart, "
                            "a new watch list, the line's use), before it reaches the limit"))

    # --- disconnections
    comps = {src: list(v) for src, v in s.components.items()} if s.components else {}
    for x in d.drops:
        comps.setdefault(x.source, [])
        if x.component not in comps[x.source]:
            comps[x.source].append(x.component)
    h = s.default_hours
    market = [x for x in d.drops if in_hours(x.start, h)]
    outages = defaultdict(list)
    for x in market:
        others = [c for c in comps.get(x.source, []) if c != x.component]
        end = x.start + timedelta(seconds=x.seconds)
        covered = any(not any(y.component == c and y.start < end and x.start < y.start + timedelta(seconds=y.seconds) for y in d.drops) for c in others)
        if x.seconds > s.failover_s and not covered:
            outages[x.source].append(x)
    by_comp = defaultdict(list)
    for x in market:
        by_comp[(x.source, x.component)].append(x)
    for (src, c), xs in sorted(by_comp.items()):
        red = len(xs) >= s.drops_red
        add(Finding("CONN-DROPS", "RED" if red else "AMBER", "connections", c,
                    f"{src} {c}: {pl(len(xs), 'drop')} in market hours in the period: " + _list(f"{x.start:%a %d %b %H:%M} ({x.seconds:g} s)" for x in xs),
                    own["infra"], None, "Read the server log and the vendor's status for those times; open a case with the vendor with the times, "
                    "and check the line, the server's memory and its watch list size"), days=3 if red else 7)
    for src, xs in sorted(outages.items()):
        lost = sum(x.seconds for x in xs)
        desks = sorted({i.desk for i in d.instruments if i.source == src and i.desk})
        add(Finding("CONN-OUTAGE", "RED", "connections", src,
                    f"{pl(len(xs), 'drop')} in market hours with nothing to take over: the desks reading {src} ({_list(desks)}) had no data for "
                    f"{lost:g} s in total, longest {max(x.seconds for x in xs):g} s on {max(xs, key=lambda x: x.seconds).start:%a %d %b %H:%M}",
                    own["infra"], None, "Add a second server or line so a drop fails over, and until then tell the desks how to switch to the other source"), days=3)
    single = sorted(src for src in {i.source for i in d.instruments} if len(comps.get(src, [])) == 1)
    for src in single:
        add(Finding("CONN-SINGLE", "AMBER", "connections", src, f"{src} is delivered through a single server ({comps[src][0]}): when it drops or is patched, "
                    "every desk on it loses its prices", own["infra"], None, "Add a second server, ideally on a second line and site, and test the failover in market hours once a quarter"), days=30)

    # --- subscriptions
    if d.usage:
        reads = defaultdict(int)
        last = {}
        for u in d.usage:
            reads[(u.source, u.code)] += u.reads
            k = (u.source, u.code)
            if u.last and (k not in last or u.last > last[k]):
                last[k] = u.last
        cutoff = s.review - timedelta(days=s.unused_days)

        def unused(i: Instrument) -> bool:
            return not reads[i.key] or (i.key in last and last[i.key] is not None and last[i.key] < cutoff)
        dup = set()
        by = defaultdict(list)
        for i in d.instruments:
            if i.underlying:
                by[(i.desk, i.underlying)].append(i)
        for (desk, und), xs in by.items():
            if len({i.source for i in xs}) > 1 and any(not unused(i) for i in xs):
                dup |= {i.key for i in xs if unused(i)}
        for desk in sorted({i.desk for i in d.instruments}):
            mine = [i for i in d.instruments if i.desk == desk]
            dd = [i for i in mine if i.key in dup]
            uu = [i for i in mine if i.key not in dup and unused(i) and not i.critical]
            if dd:
                add(Finding("SUB-DUPLICATE", "AMBER", "subscriptions", desk, f"{pl(len(dd), 'instrument')} the {desk} desk takes from two sources and reads from only one: "
                            + _list(f"{i.code} ({i.source}, {i.underlying})" for i in dd), desk_owner(desk), None,
                            "Keep the source the desk reads and remove the other from the watch list and from the entitlements before the vendor's cut-off"),
                    [i.key for i in dd], 14)
            if uu:
                add(Finding("SUB-UNUSED", "AMBER", "subscriptions", desk, f"{pl(len(uu), 'instrument')} on the {desk} watch list that nobody has read in {s.unused_days} days: "
                            + _list(i.code for i in uu), desk_owner(desk), None,
                            "Ask the desk; what nobody needs comes off the watch list, and the packages behind it go to the entitlement review"), [i.key for i in uu], 14)

    # --- tables, score and decisions
    for i in sorted(d.instruments, key=lambda i: (not bad[i.key], i.desk, i.source, i.code)):
        xs = stats.get(i.key, [])
        p99 = [x.p99 for x in xs if x.p99 is not None]
        rv.instruments.append({"instrument": i.code, "source": i.source, "service": i.service, "desk": i.desk, "asset": i.asset, "critical": "yes" if i.critical else "no",
                               "description": i.description, "days": len(xs), "updates": sum(x.updates for x in xs),
                               "max_gap_min": max((x.max_gap for x in xs), default=""), "frozen_min": max((x.frozen for x in xs), default=""),
                               "p99_ms": max(p99) if p99 else "", "crossed": sum(x.crossed for x in xs), "status": xs[-1].status if xs else "no data",
                               "reads_30d": sum(u.reads for u in d.usage if (u.source, u.code) == i.key) if d.usage else "", "findings": " ".join(sorted(bad[i.key]))})
    for src in sorted(comps):
        for c in comps[src]:
            xs = [x for x in d.drops if x.component == c]
            m = [x for x in xs if in_hours(x.start, h)]
            codes = sorted({f.code for f in rv.findings if f.subject in (c, src) and f.area == "connections"})
            rv.components.append({"component": c, "source": src, "drops_market_hours": len(m), "drops_outside": len(xs) - len(m),
                                  "longest_s": max((x.seconds for x in xs), default=0), "no_data_s": sum(x.seconds for x in outages.get(src, []) if x.component == c),
                                  "findings": " ".join(codes)})
    for desk in sorted({i.desk for i in d.instruments}):
        mine = [i for i in d.instruments if i.desk == desk]
        rv.desks.append({"desk": desk, "instruments": len(mine), "critical": sum(1 for i in mine if i.critical), "with_findings": sum(1 for i in mine if bad[i.key]),
                         "frozen_or_stale": sum(1 for i in mine if bad[i.key] & {"PRICE-FROZEN", "PRICE-STALE", "PRICE-NOTFOUND"}),
                         "unused": sum(1 for i in mine if bad[i.key] & {"SUB-UNUSED", "SUB-DUPLICATE"}), "owner": desk_owner(desk)})
    rv.total = len(d.instruments)
    rv.clean = sum(1 for i in d.instruments if not bad[i.key])
    rv.score = pct(rv.clean, rv.total) if rv.total else 100.0

    def has(*codes):
        return [f for f in rv.findings if f.code in codes]

    def dec(t, detail, owner, days):
        rv.decisions.append({"decision": t, "detail": detail, "owner": owner, "due": workday(datetime.combine(today + timedelta(days=days), time(17, 0)))})
    if has("PRICE-FROZEN", "PRICE-STALE", "PRICE-CROSSED"):
        xs = has("PRICE-FROZEN", "PRICE-STALE", "PRICE-CROSSED")
        dec("Fix the frozen and stale prices before the open", "; ".join(f"{f.subject}: " + {"PRICE-FROZEN": "frozen", "PRICE-STALE": "stale", "PRICE-CROSSED": "crossed quotes"}[f.code]
            + (" (critical)" if f.severity == "RED" else "") for f in xs), own["market_data"], 1)
    if has("PRICE-NOTFOUND"):
        dec("Replace the instruments that no longer publish", "; ".join(f"{f.subject}: {f.text.split(': ', 1)[1].split(':')[0]}" for f in has("PRICE-NOTFOUND")), own["desks"], 2)
    if has("CONN-DROPS", "CONN-OUTAGE", "CONN-SINGLE"):
        part = [f"{f.subject}: {f.text.split(': ')[1].split(' in ')[0]}" + (f", {sum(x.seconds for x in outages[f.text.split(' ')[0]] if x.component == f.subject):g} s with no data"
                if any(x.component == f.subject for xs in outages.values() for x in xs) else ", another server took over") for f in has("CONN-DROPS")]
        part += [f"{f.subject} on a single server" for f in has("CONN-SINGLE")]
        dec("Stop the drops and give every source a second server", "; ".join(part), own["infra"], 7)
    if has("LAT-HIGH", "LAT-RISING"):
        dec("Bring latency back under the limit", "; ".join(f"{f.subject}: " + ("p99 over the limit" if f.code == "LAT-HIGH" else "median rising") for f in has("LAT-HIGH", "LAT-RISING")),
            own["market_data"], 7)
    if has("SUB-UNUSED", "SUB-DUPLICATE"):
        xs = has("SUB-UNUSED", "SUB-DUPLICATE")
        n = sum(1 for r in rv.instruments if set(r["findings"].split()) & {"SUB-UNUSED", "SUB-DUPLICATE"})
        dec("Take what nobody reads off the watch lists before the vendors' cut-off", f"{pl(n, 'instrument')}: " + "; ".join(
            f"{f.subject} {f.text.split(' ')[0]} {'duplicated' if f.code == 'SUB-DUPLICATE' else 'unused'}" for f in xs), own["desks"], 14)

    red = any(f.severity == "RED" for f in rv.findings)
    amber = any(f.severity == "AMBER" for f in rv.findings)
    rv.status = "RED" if red or rv.score < s.score_red else "AMBER" if amber or rv.score < s.score_amber else "GREEN"
    rv.findings.sort(key=lambda f: (SEV[f.severity], list(AREAS).index(f.area), f.code, f.subject))
    return rv


def summary(d: Data, rv: Review) -> dict:
    codes = [set(r["findings"].split()) for r in rv.instruments]
    h = d.settings.default_hours
    return {"status": rv.status, "score": rv.score, "previous": d.settings.previous_score, "instruments": rv.total, "clean": rv.clean,
            "critical": sum(1 for i in d.instruments if i.critical), "lseg": sum(1 for i in d.instruments if i.source == "LSEG"),
            "bloomberg": sum(1 for i in d.instruments if i.source == "Bloomberg"), "days": len(rv.days),
            "frozen": sum(1 for c in codes if "PRICE-FROZEN" in c), "stale": sum(1 for c in codes if "PRICE-STALE" in c),
            "not_found": sum(1 for c in codes if "PRICE-NOTFOUND" in c), "unused": sum(1 for c in codes if c & {"SUB-UNUSED", "SUB-DUPLICATE"}),
            "drops": sum(1 for x in d.drops if in_hours(x.start, h)), "no_data_s": sum(c["no_data_s"] for c in rv.components),
            "red": sum(1 for f in rv.findings if f.severity == "RED"), "amber": sum(1 for f in rv.findings if f.severity == "AMBER"), "decisions": len(rv.decisions)}
