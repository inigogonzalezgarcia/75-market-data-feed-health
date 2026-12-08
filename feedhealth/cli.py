"""Command line: `demo` writes the fictional Woodgrove Securities data to sample_data/ and builds the outputs; `review`
runs on your own files; `stats` turns a capture of ticks into feed_stats.csv."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import report, simulate, stats
from .checks import pl, review, summary
from .model import load

OUTPUTS = ("report.html", "feed-pack.md", "instruments.csv", "components.csv", "desks.csv", "findings.csv", "actions.csv")


def run(data: Path, out: Path, title: str | None = None) -> dict:
    d = load(data)
    rv = review(d)
    title = title or f"{d.settings.organisation} · Market data feed health"
    out.mkdir(parents=True, exist_ok=True)
    (out / "report.html").write_text(report.render_html(d, rv, title), encoding="utf-8")
    (out / "feed-pack.md").write_text(report.pack_md(d, rv, title), encoding="utf-8")
    report.write_csv(out / "instruments.csv", rv.instruments, ["instrument", "source", "service", "desk", "asset", "critical", "description", "days", "updates",
                                                               "max_gap_min", "frozen_min", "p99_ms", "crossed", "status", "reads_30d", "findings"])
    report.write_csv(out / "components.csv", rv.components, ["component", "source", "drops_market_hours", "drops_outside", "longest_s", "no_data_s", "findings"])
    report.write_csv(out / "desks.csv", rv.desks, ["desk", "instruments", "critical", "with_findings", "frozen_or_stale", "unused", "owner"])
    report.write_findings(rv, out / "findings.csv")
    report.write_actions(rv, out / "actions.csv")
    return summary(d, rv)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="feedhealth", description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    dm = sub.add_parser("demo", help="write the fictional data to sample_data/ and build the outputs")
    dm.add_argument("--data", type=Path, default=Path("sample_data"))
    dm.add_argument("--out", type=Path, default=Path("output"))
    rv = sub.add_parser("review", help="build the outputs from your own files")
    rv.add_argument("data", type=Path, help="folder with instruments.csv and feed_stats.csv, and optionally connections.csv, usage.csv and settings.json")
    rv.add_argument("--out", type=Path, default=Path("output"))
    rv.add_argument("--title", help="title of the report and the pack")
    st = sub.add_parser("stats", help="turn a capture of ticks into feed_stats.csv")
    st.add_argument("ticks", type=Path, help="CSV with one row per update: time, instrument, source, bid, ask, last, latency, status")
    st.add_argument("--instruments", type=Path, help="instruments.csv, for each instrument's own market hours")
    st.add_argument("--hours", default="08:00-18:00", help="market hours for the instruments without their own (default 08:00-18:00)")
    st.add_argument("--out", type=Path, default=Path("feed_stats.csv"))
    a = p.parse_args(argv)
    try:
        if a.cmd == "stats":
            n = stats.convert(a.ticks, a.out, a.instruments, a.hours)
            print(f"{n} instrument-days written to {a.out}")
            return 0
        if a.cmd == "demo":
            simulate.write(a.data)
            sm = run(a.data, a.out)
        else:
            sm = run(a.data, a.out, a.title)
    except (FileNotFoundError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(f"{sm['status']}: {sm['score']} % of instruments with nothing to fix ({sm['clean']} of {sm['instruments']}), {sm['frozen']} frozen, {sm['stale']} stale, "
          f"{pl(sm['drops'], 'drop')} in market hours, {sm['red']} red and {sm['amber']} amber findings, {pl(sm['decisions'], 'decision')}")
    print(f"outputs in {a.out}/: {', '.join(OUTPUTS)}")
    return 0
