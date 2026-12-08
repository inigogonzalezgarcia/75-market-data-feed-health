"""The fictional demo: Woodgrove Securities, a broker with its trading floor in Madrid, reviewing the health of its
market data feeds on Tuesday 8 December 2026 at 07:30, before the open, for the last five trading days: the instruments
each desk watches on LSEG RTDS and Bloomberg B-PIPE, what the feed did with each one every day in market hours, the
drops of the distribution servers and who reads each instrument. Every company, figure and price is made up; the
problems are placed on purpose. The output is deterministic: the same files every run."""
from __future__ import annotations

import csv
import json
import random
from datetime import date, datetime
from pathlib import Path

REVIEW = datetime(2026, 12, 8, 7, 30)
DAYS = [date(2026, 12, 1), date(2026, 12, 2), date(2026, 12, 3), date(2026, 12, 4), date(2026, 12, 7)]
LSEG, BBG = ("LSEG", "ELEKTRON_DD"), ("Bloomberg", "//blp/mktdata")

SETTINGS = {
    "organisation": "Woodgrove Securities",
    "review": REVIEW.strftime("%Y-%m-%d %H:%M:%S"),
    "market_hours": "08:00-18:00",
    "stale_gap_min": 10.0,
    "frozen_amber_min": 30.0,
    "frozen_red_min": 60.0,
    "latency_p99_amber_ms": 250.0,
    "latency_p99_red_ms": 1000.0,
    "latency_days": 2,
    "latency_rise_pct": 50.0,
    "crossed_amber": 10,
    "drops_red": 3,
    "failover_s": 30.0,
    "unused_days": 30,
    "components": {"LSEG": ["ads-mad-01", "ads-mad-02"], "Bloomberg": ["bpipe-mad-01"]},
    "score_amber": 95.0,
    "score_red": 90.0,
    "previous_score": 86.2,
    "owners": {"market_data": "Market data team", "infra": "Infrastructure team", "desks": "Desk heads"},
    "desk_owners": {"Rates": "Head of rates", "Government bonds": "Head of government bonds", "Credit": "Head of credit",
                    "Equities sales": "Head of equities sales", "FX": "Head of FX", "Risk": "Head of risk"},
}

# kind: (updates per day, normal max gap in minutes, normal longest unchanged in minutes)
KIND = {"swap": (2600, 1.5, 6), "ois": (1400, 2.5, 9), "govt": (2200, 2.0, 7), "bond": (420, 5.0, 14), "illiquid": (70, 16.0, 22), "cds": (650, 4.0, 12),
        "equity": (14000, 0.4, 2), "index": (30000, 0.1, 1), "fx": (42000, 0.1, 1), "fxfwd": (3800, 1.0, 5), "vol": (2400, 1.5, 6)}


def xs(n: int) -> str:
    """A made-up corporate bond code in the form of an ISIN RIC."""
    return f"XS2{(n * 7919 + 104729) % 900000 + 100000}{n:03d}="


def instruments() -> list[dict]:
    out = []

    def add(code, src, desk, asset, kind, desc, critical=False, und="", hours="", stale=""):
        out.append({"Instrument": code, "Source": src[0], "Service": src[1], "Desk": desk, "Asset": asset, "Underlying": und, "Critical": "yes" if critical else "no",
                    "Hours": hours, "StaleAfterMin": stale, "Description": desc, "_kind": kind})
    for y in (1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 12, 15, 20, 25, 30):
        add(f"EURAB6E{y}Y=", LSEG, "Rates", "Rates", "swap", f"EUR {y}Y swap vs 6M", y in (2, 5, 10, 30), f"EUR {y}Y swap")
    for y in (1, 2, 3, 5, 7, 10, 15, 20, 30):
        add(f"EUREST{y}Y=", LSEG, "Rates", "Rates", "ois", f"EUR {y}Y €STR OIS", y in (2, 10), f"EUR {y}Y OIS")
    for y in (2, 5, 10, 30):
        add(f"EUSA{y} Curncy", BBG, "Rates", "Rates", "swap", f"EUR {y}Y swap (Bloomberg)", False, f"EUR {y}Y swap")
    for cc, name in (("DE", "Bund"), ("ES", "Bono"), ("IT", "BTP"), ("FR", "OAT"), ("PT", "OT"), ("NL", "DSL")):
        for y in (2, 5, 10, 30):
            add(f"{cc}{y}YT=RR", LSEG, "Government bonds", "Government bonds", "govt", f"{name} {y}Y benchmark", cc in ("DE", "ES", "IT") and y == 10, f"{cc} {y}Y")
    for n, (code, desc) in enumerate((("ES0000012K38=", "Bono 30 Nov 2026"), ("ES0000012L29=", "Bono 31 Oct 2027"), ("ES0000012M51=", "Obligación 30 Apr 2029"),
                                      ("ES0000012N35=", "Obligación 31 Jan 2031"), ("ES0000012P90=", "Obligación 30 Jul 2034"), ("ES0000012Q72=", "Obligación 31 Oct 2036"),
                                      ("ES0000012R55=", "Obligación 30 Jul 2041"), ("ES0000012S39=", "Obligación 31 Oct 2046"), ("ES0000012T12=", "Obligación 30 Jul 2053"),
                                      ("ES0L02701081=", "Letra 8 Jan 2027"), ("ES0L02704093=", "Letra 9 Apr 2027"), ("ES0L02710082=", "Letra 8 Oct 2027"))):
        add(code, LSEG, "Government bonds", "Government bonds", "bond", desc, n < 2)
    for cc in ("DEM", "ESP", "ITL", "FRF"):
        add(f"GT{cc}10Y Govt", BBG, "Government bonds", "Government bonds", "govt", f"{cc[:2]} 10Y generic (Bloomberg)", False, f"{cc[:2]} 10Y")
    for code, desc in (("ITRXEBE CDSI GEN 5Y Corp", "iTraxx Europe Main 5Y"), ("ITRXEXE CDSI GEN 5Y Corp", "iTraxx Crossover 5Y"),
                       ("ITRXESE CDSI GEN 5Y Corp", "iTraxx Senior Financials 5Y"), ("ITRXEUE CDSI GEN 5Y Corp", "iTraxx Subordinated Financials 5Y")):
        add(code, BBG, "Credit", "Credit", "cds", desc, "Main" in desc or "Crossover" in desc)
    names = ["SANTAN", "BBVASM", "TELEFO", "IBESM", "REPSM", "ACSSM", "FERSM", "AMSSM", "CABKSM", "NTGYSM", "ENGSM", "REDSM", "ACXSM", "GRFSM", "MAPSM", "SABSM"]
    for n, nm in enumerate(names):
        add(f"{nm} CDS EUR SR 5Y D14 Corp", BBG, "Credit", "Credit", "cds", f"{nm} 5Y CDS")
    for n in range(26):
        illiquid = n % 3 == 2
        add(xs(n), LSEG, "Credit", "Credit", "illiquid" if illiquid else "bond",
            f"Corporate bond {n + 1:02d}{' (thin)' if illiquid else ''}", False, "", "", "30" if illiquid else "")
    for code, desc in ((".IBEX", "IBEX 35"), (".STOXX50E", "Euro Stoxx 50"), (".GDAXI", "DAX"), (".FCHI", "CAC 40"), (".FTMIB", "FTSE MIB")):
        add(code, LSEG, "Equities sales", "Equities", "index", desc, code in (".IBEX", ".STOXX50E"), "", "09:00-17:35")
    eq = ["SAN.MC", "BBVA.MC", "ITX.MC", "IBE.MC", "TEF.MC", "REP.MC", "CABK.MC", "AMS.MC", "FER.MC", "ACS.MC", "ELE.MC", "NTGY.MC", "AENA.MC", "CLNX.MC",
          "GRF.MC", "MAP.MC", "SAB.MC", "BKT.MC", "MRL.MC", "IAG.MC", "ACX.MC", "ENG.MC", "RED.MC", "MTS.MC", "LOG.MC", "COL.MC", "SCYR.MC", "VIS.MC",
          "UNI.MC", "IDR.MC", "SLR.MC", "ANE.MC", "PUIG.MC", "FDR.MC", "CIE.MC", "MEL.MC"]
    for code in eq:
        add(code, LSEG, "Equities sales", "Equities", "equity", code.split(".")[0], False, "", "09:00-17:35")
    for code in ("SAN SM Equity", "BBVA SM Equity", "ITX SM Equity", "IBE SM Equity", "TEF SM Equity", "REP SM Equity", "CABK SM Equity", "AMS SM Equity",
                 "SX5E Index", "IBEX Index"):
        add(code, BBG, "Equities sales", "Equities", "index" if "Index" in code else "equity", f"{code.split(' ')[0]} (Bloomberg)", False, "", "09:00-17:35")
    for code, desc, crit in (("EUR=", "EUR/USD spot", True), ("GBP=", "GBP/USD spot", True), ("JPY=", "USD/JPY spot", False), ("CHF=", "USD/CHF spot", False),
                             ("EURGBP=", "EUR/GBP spot", False), ("EURCHF=", "EUR/CHF spot", False), ("EURJPY=", "EUR/JPY spot", False),
                             ("EURSEK=", "EUR/SEK spot", False), ("EURNOK=", "EUR/NOK spot", False), ("EURPLN=", "EUR/PLN spot", False)):
        add(code, LSEG, "FX", "FX", "fx", desc, crit, "", "07:00-22:00")
    for t in ("1M", "2M", "3M", "6M", "9M", "1Y"):
        add(f"EUR{t}=", LSEG, "FX", "FX", "fxfwd", f"EUR/USD {t} forward points", False, "", "07:00-22:00")
    for code in ("EURUSD Curncy", "GBPUSD Curncy", "EURGBP Curncy", "USDJPY Curncy"):
        add(code, BBG, "FX", "FX", "fx", f"{code[:3]}/{code[3:6]} (Bloomberg)", False, "", "07:00-22:00")
    for code, desc in ((".V2TX", "VSTOXX"), (".VIX", "VIX"), ("EURIBOR3MD=", "3M Euribor fixing"), ("EURIBOR6MD=", "6M Euribor fixing"), ("EUROSTR=", "€STR"),
                       ("EUR3MDEPO=", "EUR 3M deposit"), ("FGBLH7", "Bund future Mar 2027"), ("FGBMH7", "Bobl future Mar 2027")):
        add(code, LSEG, "Risk", "Risk", "vol" if code.startswith(".V") else "fxfwd", desc, code.startswith("FGB"))
    for code in ("V2X Index", "VIX Index"):
        add(code, BBG, "Risk", "Risk", "vol", f"{code.split(' ')[0]} (Bloomberg)", False)
    return out


# instrument: {day index: {field: value}} placed on purpose
PLACED = {
    "EURAB6E10Y=": {2: {"frozen": 184, "updates": 1240}},
    "ITRXESE CDSI GEN 5Y Corp": {3: {"frozen": 52}},
    ".V2TX": {2: {"frozen": 41}},
    "ES10YT=RR": {1: {"gap": 23}},
    xs(5): {4: {"gap": 47}},
    xs(14): {1: {"gap": 35}},
}
NOT_FOUND = {"ES0000012K38=": (0, "Not found"), xs(6): (1, "Not found"), "EUR6M=": (4, "Not entitled")}
LAT_RED = {"EUR=": [2, 3, 4], "GBP=": [3, 4]}
LAT_AMBER = ["SAN SM Equity", "BBVA SM Equity", "ITX SM Equity", "IBE SM Equity", "TEF SM Equity", "SX5E Index"]
DROPS = [  # start, source, component, seconds, event, note
    ("2026-12-01 10:42:07", "Bloomberg", "bpipe-mad-01", 48, "Disconnect", "Connection to the Bloomberg data centre lost; reconnected"),
    ("2026-12-02 14:31:55", "Bloomberg", "bpipe-mad-01", 112, "Disconnect", "Connection to the Bloomberg data centre lost; reconnected"),
    ("2026-12-03 06:30:00", "LSEG", "ads-mad-02", 240, "Restart", "Planned restart after the watch list change"),
    ("2026-12-03 11:15:20", "LSEG", "ads-mad-02", 22, "Disconnect", "Lost the upstream connection to the ADH; consumers moved to ads-mad-01"),
    ("2026-12-03 15:58:41", "Bloomberg", "bpipe-mad-01", 37, "Disconnect", "Connection to the Bloomberg data centre lost; reconnected"),
    ("2026-12-04 16:40:03", "LSEG", "ads-mad-02", 19, "Disconnect", "Lost the upstream connection to the ADH; consumers moved to ads-mad-01"),
    ("2026-12-05 03:00:00", "Bloomberg", "bpipe-mad-01", 300, "Restart", "Weekend patching"),
    ("2026-12-07 09:06:12", "Bloomberg", "bpipe-mad-01", 64, "Disconnect", "Connection to the Bloomberg data centre lost; reconnected"),
]
OUTAGE_DAY = {0: 48, 1: 112, 2: 37, 4: 64}   # Bloomberg minutes with no data on those days (seconds)
UNUSED = {"Equities sales": ["CIE.MC", "MEL.MC", "FDR.MC", "SLR.MC", "ANE.MC", "IDR.MC", "UNI.MC", ".FTMIB", "VIS.MC"],
          "Credit": ["GRFSM CDS EUR SR 5Y D14 Corp", "SABSM CDS EUR SR 5Y D14 Corp", "MAPSM CDS EUR SR 5Y D14 Corp", "ACXSM CDS EUR SR 5Y D14 Corp",
                     "ITRXEUE CDSI GEN 5Y Corp", "REDSM CDS EUR SR 5Y D14 Corp"],
          "Government bonds": ["NL30YT=RR", "PT30YT=RR"], "Risk": ["VIX Index"]}
DUPLICATE_UNREAD = ["EUSA2 Curncy", "EUSA5 Curncy", "EUSA30 Curncy", "GTITL10Y Govt", "GTFRF10Y Govt"]
CONSUMERS = {"Rates": ["Rates pricer", "Excel RTD · rates desk", "Curve builder"], "Government bonds": ["Bond pricer", "Excel RTD · government bonds desk"],
             "Credit": ["Credit pricer", "Excel RTD · credit desk"], "Equities sales": ["Sales sheets", "Order management"],
             "FX": ["FX pricing engine", "Excel RTD · FX desk"], "Risk": ["Risk engine", "Excel RTD · risk"]}


def write(folder: Path) -> None:
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    rnd = random.Random(75)
    ins = instruments()
    stats = []
    for i in ins:
        upd, gap, frz = KIND[i["_kind"]]
        code, bbg = i["Instrument"], i["Source"] == "Bloomberg"
        for n, day in enumerate(DAYS):
            u = int(upd * rnd.uniform(0.7, 1.3))
            g = round(gap * rnd.uniform(0.4, 1.0), 1)
            f = round(frz * rnd.uniform(0.3, 1.0), 1)
            if bbg and n in OUTAGE_DAY and i["_kind"] not in ("illiquid", "bond"):
                g = max(g, round(OUTAGE_DAY[n] / 60 + rnd.uniform(0.1, 0.4), 1))
            fac = (1.0, 1.0, 1.3, 1.6, 1.7)[n] if not bbg else 1.0
            p50 = round((rnd.uniform(26, 40) if bbg else rnd.uniform(30, 44)) * fac)
            p99 = round(p50 * rnd.uniform(2.1, 2.6))
            crossed = rnd.choice((0, 0, 0, 0, 0, 1)) if i["_kind"] in ("fx", "equity", "govt") else 0
            status = "OK"
            if code in LAT_RED and n in LAT_RED[code]:
                p99 = round(rnd.uniform(1150, 1480))
            if code in LAT_AMBER and n in (1, 2, 4):
                p99 = round(rnd.uniform(290, 480))
            if code == "EURGBP=":
                crossed = (3, 4, 6, 4, 6)[n]
            for field, v in PLACED.get(code, {}).get(n, {}).items():
                if field == "frozen":
                    f = v
                elif field == "gap":
                    g = v
                elif field == "updates":
                    u = v
            if code in NOT_FOUND and n >= NOT_FOUND[code][0]:
                status = NOT_FOUND[code][1]
                u, g, f, p50, p99, crossed = 0, 0, 0, "", "", 0
            stats.append({"Date": day.isoformat(), "Instrument": code, "Source": i["Source"], "Updates": u, "MaxGapMin": g, "FrozenMin": f,
                          "P50Ms": p50, "P99Ms": p99, "Crossed": crossed, "Status": status})
    usage = []
    unused = {c for v in UNUSED.values() for c in v} | set(DUPLICATE_UNREAD)
    for i in ins:
        code, desk = i["Instrument"], i["Desk"]
        cons = CONSUMERS[desk]
        if code in unused:
            last = datetime(2026, 9 + rnd.randint(0, 1), rnd.randint(1, 28), rnd.randint(8, 17), rnd.randint(0, 59))
            usage.append({"Instrument": code, "Source": i["Source"], "Desk": desk, "Consumer": cons[-1], "Reads30d": 0, "LastRead": last.strftime("%Y-%m-%d %H:%M")})
            continue
        for c in rnd.sample(cons, k=rnd.randint(1, len(cons))):
            usage.append({"Instrument": code, "Source": i["Source"], "Desk": desk, "Consumer": c, "Reads30d": rnd.randint(40, 4000),
                          "LastRead": datetime(2026, 12, 7, rnd.randint(8, 17), rnd.randint(0, 59)).strftime("%Y-%m-%d %H:%M")})
    _csv(folder / "instruments.csv", [{k: v for k, v in i.items() if not k.startswith("_")} for i in ins])
    _csv(folder / "feed_stats.csv", stats)
    _csv(folder / "connections.csv", [{"Start": a, "Source": b, "Component": c, "DurationS": s, "Event": e, "Note": n} for a, b, c, s, e, n in DROPS])
    _csv(folder / "usage.csv", usage)
    (folder / "settings.json").write_text(json.dumps(SETTINGS, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _csv(path: Path, rows: list[dict]) -> None:
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
