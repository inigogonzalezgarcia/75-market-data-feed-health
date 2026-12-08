import csv
import hashlib
import json
from datetime import datetime, time
from pathlib import Path

from feedhealth import simulate
from feedhealth.checks import review, summary
from feedhealth.cli import OUTPUTS, run
from feedhealth.model import hours, load, num, source, status
from feedhealth.stats import convert, percentile

NOW = datetime(2026, 12, 8, 7, 30)
DAYS = ["2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04", "2026-12-07"]
IH = ["Instrument", "Source", "Service", "Desk", "Asset", "Underlying", "Critical", "Hours", "StaleAfterMin", "Description"]
SH = ["Date", "Instrument", "Source", "Updates", "MaxGapMin", "FrozenMin", "P50Ms", "P99Ms", "Crossed", "Status"]


def ins(code, src="LSEG", desk="Rates", critical=False, und="", stale=""):
    return [code, src, "ELEKTRON_DD" if src == "LSEG" else "//blp/mktdata", desk, desk, und, "yes" if critical else "no", "", stale, ""]


def day(code, d, src="LSEG", updates=2000, gap=1.0, frozen=5.0, p50=30, p99=80, crossed=0, st="OK"):
    return [d, code, src, updates, gap, frozen, p50, p99, crossed, st]


def clean(code, src="LSEG", **kw):
    return [day(code, d, src, **kw) for d in DAYS]


def write(folder: Path, instruments, stats, connections=None, usage=None, settings=None) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    files = (("instruments.csv", IH, instruments), ("feed_stats.csv", SH, stats),
             ("connections.csv", ["Start", "Source", "Component", "DurationS", "Event"], connections),
             ("usage.csv", ["Instrument", "Source", "Desk", "Consumer", "Reads30d", "LastRead"], usage))
    for name, header, rows in files:
        if rows is None:
            continue
        with (folder / name).open("w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow(header)
            w.writerows(rows)
    (folder / "settings.json").write_text(json.dumps({"organisation": "Test", "review": NOW.strftime("%Y-%m-%d %H:%M:%S"), **(settings or {})}), encoding="utf-8")
    return folder


def codes(rv):
    return [(f.code, f.severity, f.subject) for f in rv.findings]


def test_helpers():
    assert source("Refinitiv TREP") == "LSEG" and source("RTDS") == "LSEG" and source("B-PIPE") == "Bloomberg" and source("Server API") == "Bloomberg"
    assert hours("07:00-22:00", None) == (time(7), time(22)) and hours("", "x") == "x"
    assert num("1,5") == 1.5 and num("1,240") == 1240 and num("") is None
    assert status("") == "OK" and status("NotFound") == "Not found" and status("Not entitled") == "Not entitled" and status("Stale") == "Stale"
    assert percentile([5, 1, 3, 2, 4], 50) == 3 and percentile([1] * 99 + [100], 99) == 1 and percentile([], 50) is None


def test_clean_feed_has_no_findings(tmp_path):
    d = load(write(tmp_path, [ins("EUR=", critical=True), ins("EURUSD Curncy", "Bloomberg")], clean("EUR=") + clean("EURUSD Curncy", "Bloomberg"),
                   [], [["EUR=", "LSEG", "Rates", "Pricer", 900, "2026-12-07 10:00"], ["EURUSD Curncy", "Bloomberg", "Rates", "Pricer", 50, "2026-12-07 10:00"]],
                   {"components": {"LSEG": ["a", "b"], "Bloomberg": ["c", "d"]}}))
    rv = review(d)
    assert rv.findings == [] and rv.status == "GREEN" and rv.score == 100.0 and not rv.decisions


def test_frozen_prices(tmp_path):
    st = clean("A=") + clean("B=") + clean("C=")
    st[2][5] = 75     # A= critical, 75 min unchanged
    st[5 + 3][5] = 75  # B= not critical
    st[10 + 1][5], st[10 + 1][9] = 300, "Not found"   # C= frozen but not live does not count
    rv = review(load(write(tmp_path, [ins("A=", critical=True), ins("B="), ins("C=")], st)))
    c = codes(rv)
    assert ("PRICE-FROZEN", "RED", "A=") in c and ("PRICE-FROZEN", "AMBER", "B=") in c and not [x for x in c if x[0] == "PRICE-FROZEN" and x[2] == "C="]
    assert "3 h" not in rv.findings[0].text and "1 h 15 min" not in rv.findings[0].text and "75 min" in rv.findings[0].text


def test_stale_with_own_limit(tmp_path):
    st = clean("A=") + clean("THIN=") + clean("THIN2=")
    st[1][4] = 23     # A= critical, 23 min with no update
    st[5][4] = 25     # THIN= under its own limit of 30
    st[10][4] = 47    # THIN2= over it
    rv = review(load(write(tmp_path, [ins("A=", critical=True), ins("THIN=", stale="30"), ins("THIN2=", stale="30")], st)))
    c = codes(rv)
    assert ("PRICE-STALE", "RED", "A=") in c and ("PRICE-STALE", "AMBER", "THIN2=") in c and not [x for x in c if x[2] == "THIN="]


def test_not_found_and_not_entitled(tmp_path):
    st = clean("OLD=") + clean("FWD=")
    for r in st[2:5]:
        r[9] = "Not found"
    st[9][9] = "NotEntitled"
    rv = review(load(write(tmp_path, [ins("OLD=", desk="Government bonds", critical=True), ins("FWD=", desk="FX")], st,
                           settings={"desk_owners": {"Government bonds": "Head of government bonds"}})))
    f = {x.subject: x for x in rv.findings}
    assert f["OLD="].code == "PRICE-NOTFOUND" and f["OLD="].severity == "RED" and "since Thu 03 Dec" in f["OLD="].text and f["OLD="].owner == "Head of government bonds"
    assert f["FWD="].severity == "AMBER" and "entitlement" in f["FWD="].text and f["FWD="].owner == "Market data team"


def test_crossed_quotes(tmp_path):
    rv = review(load(write(tmp_path, [ins("EURGBP="), ins("EURCHF=")], clean("EURGBP=", crossed=3) + clean("EURCHF=", crossed=1))))
    assert codes(rv) == [("PRICE-CROSSED", "AMBER", "EURGBP=")] and "15 quotes" in rv.findings[0].text


def test_latency(tmp_path):
    st = clean("EUR=") + clean("JPY=") + [day("X Equity", d, "Bloomberg", p99=300 if n < 2 else 90) for n, d in enumerate(DAYS)]
    for n in (2, 3):
        st[n][7] = 1400   # critical, over the red limit on 2 days
    st[5][7] = 1400       # not critical, 1 day only
    for n, r in enumerate(st[:10]):
        r[6] = 30 if n % 5 < 2 else 60   # the service's median doubles
    rv = review(load(write(tmp_path, [ins("EUR=", critical=True), ins("JPY="), ins("X Equity", "Bloomberg")], st)))
    c = codes(rv)
    assert ("LAT-HIGH", "RED", "LSEG ELEKTRON_DD") in c and ("LAT-HIGH", "AMBER", "Bloomberg //blp/mktdata") in c
    assert ("LAT-RISING", "AMBER", "LSEG ELEKTRON_DD") in c and len([x for x in c if x[0] == "LAT-HIGH"]) == 2


def test_drops_and_outages(tmp_path):
    con = [["2026-12-01 10:00", "Bloomberg", "bp-1", 50, "Disconnect"], ["2026-12-02 11:00", "Bloomberg", "bp-1", 20, "Disconnect"],
           ["2026-12-03 12:00", "Bloomberg", "bp-1", 90, "Disconnect"], ["2026-12-05 03:00", "Bloomberg", "bp-1", 900, "Restart"],
           ["2026-12-01 10:00", "LSEG", "ads-2", 60, "Disconnect"], ["2026-12-02 07:00", "LSEG", "ads-2", 60, "Disconnect"]]
    rv = review(load(write(tmp_path, [ins("A="), ins("B Curncy", "Bloomberg")], clean("A=") + clean("B Curncy", "Bloomberg"), con,
                           settings={"components": {"LSEG": ["ads-1", "ads-2"]}})))
    c = codes(rv)
    assert ("CONN-DROPS", "RED", "bp-1") in c and ("CONN-DROPS", "AMBER", "ads-2") in c
    out = [f for f in rv.findings if f.code == "CONN-OUTAGE"]
    assert len(out) == 1 and out[0].subject == "Bloomberg" and "140 s" in out[0].text      # the 20 s drop and the weekend restart do not count
    assert ("CONN-SINGLE", "AMBER", "Bloomberg") in c and not [x for x in c if x[0] == "CONN-SINGLE" and x[2] == "LSEG"]
    comp = {x["component"]: x for x in rv.components}
    assert comp["bp-1"]["drops_market_hours"] == 3 and comp["bp-1"]["drops_outside"] == 1 and comp["ads-1"]["drops_market_hours"] == 0


def test_unused_and_duplicate_subscriptions(tmp_path):
    i = [ins("EURAB6E10Y=", und="EUR 10Y"), ins("EUSA10 Curncy", "Bloomberg", und="EUR 10Y"), ins("OLD=", desk="Equities sales"), ins("NEVER=", desk="Equities sales"),
         ins("KEY=", desk="Equities sales", critical=True)]
    st = sum((clean(x[0], x[1]) for x in i), [])
    use = [["EURAB6E10Y=", "LSEG", "Rates", "Pricer", 500, "2026-12-07 10:00"], ["EUSA10 Curncy", "Bloomberg", "Rates", "Sheets", 0, "2026-09-01 10:00"],
           ["OLD=", "LSEG", "Equities sales", "Sheets", 4, "2026-10-01 10:00"]]
    rv = review(load(write(tmp_path, i, st, None, use)))
    f = {x.code: x for x in rv.findings}
    assert f["SUB-DUPLICATE"].subject == "Rates" and "EUSA10 Curncy" in f["SUB-DUPLICATE"].text
    assert f["SUB-UNUSED"].subject == "Equities sales" and "OLD=" in f["SUB-UNUSED"].text and "NEVER=" in f["SUB-UNUSED"].text and "KEY=" not in f["SUB-UNUSED"].text
    assert rv.score == 40.0 and rv.decisions[-1]["decision"].startswith("Take what nobody reads")


def test_ticks_to_stats(tmp_path):
    rows = [["Time", "RIC", "Source", "BID", "ASK", "TRDPRC_1", "LatencyMs", "Status"]]
    rows += [["2026-12-03 07:59:00", "A=", "TREP", 1, 2, "", 10, ""]]                                 # before the open: ignored
    rows += [[f"2026-12-03 08:{m:02d}:00", "A=", "TREP", 1, 2, "", 10 + m, ""] for m in range(0, 50)]  # same price 08:00-08:49
    rows += [["2026-12-03 08:50:00", "A=", "TREP", 1.1, 1.0, "", 500, ""], ["2026-12-03 17:30:00", "A=", "TREP", 1.2, 1.3, "", 20, "OK"]]
    with (tmp_path / "ticks.csv").open("w", newline="") as fh:
        csv.writer(fh).writerows(rows)
    assert convert(tmp_path / "ticks.csv", tmp_path / "feed_stats.csv") == 1
    r = list(csv.DictReader((tmp_path / "feed_stats.csv").open()))[0]
    assert r["Source"] == "LSEG" and r["Updates"] == "52" and r["FrozenMin"] == "50.0" and r["MaxGapMin"] == "520.0" and r["Crossed"] == "1"
    assert r["P50Ms"] == "34.0" and r["P99Ms"] == "500.0" and r["Status"] == "OK"


def test_other_column_names(tmp_path):
    (tmp_path / "instruments.csv").write_text("RIC;Platform;Team;Pricing\nEUR=;Refinitiv;FX;y\n", encoding="utf-8")
    (tmp_path / "feed_stats.csv").write_text("Day;RIC;Platform;Ticks;MaxGap;Unchanged (min);Latency p99;Status\n03/12/2026;EUR=;RTDS;100;2;80;90;ok\n", encoding="utf-8")
    d = load(tmp_path)
    assert d.instruments[0].critical and d.instruments[0].source == "LSEG" and d.stats[0].frozen == 80
    assert codes(review(d)) == [("PRICE-FROZEN", "RED", "EUR=")]


def test_demo_end_to_end(tmp_path):
    simulate.write(tmp_path / "data")
    sm = run(tmp_path / "data", tmp_path / "out")
    assert all((tmp_path / "out" / f).exists() for f in OUTPUTS)
    assert sm["status"] == "RED" and sm["instruments"] == 195 and sm["clean"] == 154 and sm["score"] == 79.0
    assert (sm["frozen"], sm["stale"], sm["not_found"], sm["drops"], sm["no_data_s"], sm["unused"]) == (3, 3, 3, 6, 261, 23)
    assert (sm["red"], sm["amber"], sm["decisions"]) == (6, 17, 5)
    pack = (tmp_path / "out" / "feed-pack.md").read_text(encoding="utf-8")
    assert "3 h 04 min on Thu 03 Dec" in pack and "EURAB6E10Y=" in pack


def test_demo_is_deterministic(tmp_path):
    def digest(folder):
        return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(folder.iterdir())}
    simulate.write(tmp_path / "a")
    simulate.write(tmp_path / "b")
    assert digest(tmp_path / "a") == digest(tmp_path / "b")
    assert digest(tmp_path / "a") == digest(Path(__file__).parent.parent / "sample_data")
