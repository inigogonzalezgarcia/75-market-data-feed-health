"""Outputs: report.html (score and tiles, decisions, every finding by area, the desks, the distribution servers and the
instruments with a finding), feed-pack.md (one page for the review) and the CSVs: instruments, components, desks,
findings and actions."""
from __future__ import annotations

import csv
import html
from pathlib import Path

from .checks import AREAS, Review, mins, pl, summary
from .model import FILES, Data

e = html.escape


def write_csv(path: Path, rows: list[dict], header: list[str]) -> None:
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=header, lineterminator="\n", extrasaction="ignore")
        w.writeheader()
        w.writerows([{k: ("" if r.get(k) is None else r.get(k)) for k in header} for r in rows])


def _when(x) -> str:
    return "" if not x else f"{x:%a %d %b %Y}"


def write_findings(rv: Review, path: Path) -> None:
    write_csv(path, [{"severity": f.severity, "area": AREAS[f.area], "code": f.code, "subject": f.subject, "finding": f.text, "owner": f.owner,
                      "due": f.due.strftime("%Y-%m-%d") if f.due else "", "action": f.action} for f in rv.findings],
              ["severity", "area", "code", "subject", "finding", "owner", "due", "action"])


def write_actions(rv: Review, path: Path) -> None:
    write_csv(path, [{"ref": f"A{n:03d}", "severity": f.severity, "action": f.action, "subject": f.subject, "owner": f.owner,
                      "due": f.due.strftime("%Y-%m-%d") if f.due else "", "done": ""} for n, f in enumerate(rv.findings, 1)],
              ["ref", "severity", "action", "subject", "owner", "due", "done"])


def _trend(d: Data, rv: Review) -> str:
    p = d.settings.previous_score
    if p is None:
        return ""
    diff = round(rv.score - p, 1)
    return f"{'+' if diff >= 0 else ''}{diff} points on the last review ({p} %)"


def _period(rv: Review) -> str:
    return "" if not rv.days else f"{rv.days[0]:%a %d %b} to {rv.days[-1]:%a %d %b %Y}"


def pack_md(d: Data, rv: Review, title: str) -> str:
    s, sm = d.settings, summary(d, rv)
    out = [f"# {title}", "", f"Review of {s.review:%a %d %b %Y %H:%M} · {pl(sm['days'], 'trading day')} ({_period(rv)}) · "
           f"{pl(sm['instruments'], 'instrument')} ({sm['lseg']} LSEG, {sm['bloomberg']} Bloomberg; {sm['critical']} critical)", "",
           f"**Result: {rv.status}** · instruments with nothing to fix **{rv.score} %** ({sm['clean']} of {sm['instruments']})"
           + (f" · {_trend(d, rv)}" if _trend(d, rv) else ""), "", "## Decisions", ""]
    out += [f"{n}. **{x['decision']}** — {x['detail']} · {x['owner']} · by {_when(x['due'])}" for n, x in enumerate(rv.decisions, 1)] or ["None this time."]
    out += ["", "## Red findings", ""]
    out += [f"- **{f.code}** · {f.subject}: {f.text} → {f.action} · {f.owner} · by {_when(f.due)}" for f in rv.findings if f.severity == "RED"] or ["None."]
    out += ["", "## Amber findings", ""]
    out += [f"- **{f.code}** · {f.subject}: {f.text}" for f in rv.findings if f.severity == "AMBER"] or ["None."]
    out += ["", "## Desks", "", "| Desk | Instruments | Critical | With a finding | Frozen, stale or gone | Unused | Owner |", "|---|---:|---:|---:|---:|---:|---|"]
    out += [f"| {x['desk']} | {x['instruments']} | {x['critical']} | {x['with_findings']} | {x['frozen_or_stale']} | {x['unused']} | {x['owner']} |" for x in rv.desks]
    out += ["", "## Distribution servers", "", "| Server | Source | Drops in market hours | Outside | Longest | No data | Findings |", "|---|---|---:|---:|---:|---:|---|"]
    out += [f"| {c['component']} | {c['source']} | {c['drops_market_hours']} | {c['drops_outside']} | {c['longest_s']:g} s | {c['no_data_s']:g} s | {c['findings']} |"
            for c in rv.components] or ["| none | | | | | | |"]
    out += ["", "## Headlines", "",
            f"- {pl(sm['frozen'], 'instrument')} with a frozen price, {sm['stale']} stale and {sm['not_found']} that no longer publish.",
            f"- {pl(sm['drops'], 'drop')} of the distribution servers in market hours; {sm['no_data_s']:g} s with no data for a whole source.",
            f"- {pl(sm['unused'], 'instrument')} on the watch lists that nobody reads, or reads from the other source.",
            f"- {sm['red']} red and {sm['amber']} amber findings, {pl(sm['decisions'], 'decision')}."]
    out += ["", "## Sources", ""] + [f"- {FILES[k]} ({k}): {v} rows" for k, v in d.sources.items()]
    out += ["", "## Notes", "", "- The score is the share of instruments with no finding: frozen, stale, gone, crossed, latency or unused.",
            "- The distribution servers do not count in the score but set the result. Every finding and action: findings.csv and actions.csv.", ""]
    return "\n".join(out)


CSS = """
:root{--bg:#f2eee6;--card:#fbf8f3;--ink:#0e1a24;--muted:#5d6670;--line:#e2dccf;--ok:#1e7a4c;--warn:#a46200;--bad:#b42318;--track:#e8e2d6}
@media (prefers-color-scheme:dark){:root{--bg:#0e1a24;--card:#142331;--ink:#f2eee6;--muted:#a9b3bb;--line:#24364a;--ok:#4cc38a;
--warn:#f0a83a;--bad:#f2685c;--track:#2b333b}}
*{box-sizing:border-box}body{border-top:4px solid #c4672b}h1{font-weight:800;letter-spacing:-.025em;text-transform:uppercase;line-height:1.05}h1::before{content:"IGG · IT Ops toolkit";display:block;font:600 11px/1.4 ui-monospace,SFMono-Regular,Menlo,monospace;letter-spacing:.14em;text-transform:uppercase;color:#c4672b;margin-bottom:10px}body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 system-ui,-apple-system,Segoe UI,sans-serif}
main{max-width:1100px;margin:0 auto;padding:28px 18px 60px}h1{font-size:26px;margin:0 0 4px}h2{font-size:18px;margin:34px 0 12px}
.muted{color:var(--muted)}.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;margin-top:20px}
.tile{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px 16px}.tile b{display:block;font-size:24px;white-space:nowrap}
.overall{display:inline-block;margin-top:14px;padding:6px 14px;border-radius:99px;font-weight:700;border:2px solid currentColor}
table{width:100%;border-collapse:collapse;background:var(--card);border:1px solid var(--line);border-radius:10px;overflow:hidden}
th,td{text-align:left;padding:8px 10px;border-bottom:1px solid var(--line);vertical-align:top}
th{font-size:12px;text-transform:uppercase;letter-spacing:.04em;color:var(--muted)}tr:last-child td{border-bottom:0}.wrap{overflow-x:auto}
.num{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
.pill{display:inline-block;white-space:nowrap;padding:1px 8px;border-radius:99px;font-size:12px;font-weight:600;border:1px solid currentColor}
.red{color:var(--bad)}.amber{color:var(--warn)}.green{color:var(--ok)}.grey{color:var(--muted)}td.fix{font-size:13px;color:var(--muted);min-width:200px;max-width:340px}
.bar{display:inline-block;width:90px;height:8px;border-radius:4px;background:var(--track);vertical-align:middle;margin-right:8px;overflow:hidden}
.code{white-space:nowrap;font-size:13px}.subj{min-width:120px;overflow-wrap:normal}.bar i{display:block;height:100%}.brk{overflow-wrap:anywhere;word-break:break-word}footer{margin-top:40px;font-size:13px}
"""
COLOUR = {"RED": "red", "AMBER": "amber", "GREEN": "green", "yes": "green", "no": "red"}


def _pill(x: str) -> str:
    return f"<span class='pill {COLOUR.get(x, 'grey')}'>{e(x)}</span>"


def _table(head: list[str], rows: list[str], empty: str = "Nothing to show.") -> str:
    if not rows:
        rows = [f"<tr><td colspan='{len(head)}'>{e(empty)}</td></tr>"]
    return "<div class='wrap'><table><tr>" + "".join(f"<th>{e(h)}</th>" for h in head) + "</tr>" + "".join(rows) + "</table></div>"


def _bar(v: float, top: float, cls: str) -> str:
    w = 0 if not top else max(2, min(100, round(100 * v / top)))
    return f"<span class='bar'><i class='{cls}' style='width:{w}%;background:currentColor'></i></span>"


def render_html(d: Data, rv: Review, title: str) -> str:
    s, sm = d.settings, summary(d, rv)
    h = ["<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>",
         f"<title>{e(title)}</title><style>{CSS}</style></head><body><main>",
         f"<h1>{e(title)}</h1><p class='muted'>Review of {s.review:%a %d %b %Y %H:%M} · {e(_period(rv))} · market hours {e(s.market_hours)} · "
         + ", ".join(f"{FILES[k]} ({v})" for k, v in d.sources.items()) + "</p>",
         f"<span class='overall {rv.status.lower()}'>{rv.status} · {rv.score} % of instruments with nothing to fix</span>"
         + (f" <span class='muted'>{e(_trend(d, rv))}</span>" if _trend(d, rv) else ""), "<div class='tiles'>"]
    tiles = [("Instruments", sm["instruments"]), ("Nothing to fix", sm["clean"]), ("Critical", sm["critical"]), ("Frozen / stale", f"{sm['frozen']} / {sm['stale']}"),
             ("Drops in market hours", sm["drops"]), ("No data", f"{sm['no_data_s']:g} s"), ("Unused", sm["unused"]), ("Red / amber", f"{sm['red']} / {sm['amber']}"),
             ("Decisions", sm["decisions"])]
    h += [f"<div class='tile'><span class='muted'>{e(k)}</span><b>{e(str(v))}</b></div>" for k, v in tiles] + ["</div>"]
    h.append("<h2>Decisions</h2>")
    h.append(_table(["Decision", "Detail", "Owner", "Due"], [f"<tr><td><b>{e(x['decision'])}</b></td><td class='brk'>{e(x['detail'])}</td>"
                    f"<td>{e(x['owner'])}</td><td class='num'>{e(_when(x['due']))}</td></tr>" for x in rv.decisions], "No decisions this time."))
    for area, label in AREAS.items():
        fs = [f for f in rv.findings if f.area == area]
        h.append(f"<h2>{e(label)} <span class='muted'>({len(fs)})</span></h2>")
        h.append(_table(["", "Code", "Subject", "Finding", "Action", "Owner", "Due"], [f"<tr><td>{_pill(f.severity)}</td><td class='code'>{e(f.code)}</td>"
                        f"<td class='subj brk'><b>{e(f.subject)}</b></td><td class='brk'>{e(f.text)}</td><td class='fix'>{e(f.action)}</td><td>{e(f.owner)}</td>"
                        f"<td class='num'>{e(_when(f.due))}</td></tr>" for f in fs], "Nothing to report."))
    h.append("<h2>Desks</h2>")
    top = max((x["instruments"] for x in rv.desks), default=0)
    h.append(_table(["Desk", "Instruments", "Critical", "With a finding", "Frozen, stale or gone", "Unused", "Owner"],
                    [f"<tr><td><b>{e(x['desk'])}</b></td><td class='num'>{_bar(x['instruments'], top, 'grey')}{x['instruments']}</td><td class='num'>{x['critical']}</td>"
                     f"<td class='num {'amber' if x['with_findings'] else 'green'}'>{x['with_findings']}</td><td class='num {'red' if x['frozen_or_stale'] else ''}'>{x['frozen_or_stale']}</td>"
                     f"<td class='num'>{x['unused']}</td><td>{e(x['owner'])}</td></tr>" for x in rv.desks]))
    h.append("<h2>Distribution servers</h2>")
    h.append(_table(["Server", "Source", "Drops in market hours", "Outside", "Longest", "No data", "Findings"],
                    [f"<tr><td><b>{e(c['component'])}</b></td><td>{e(c['source'])}</td><td class='num {'red' if c['drops_market_hours'] >= s.drops_red else 'amber' if c['drops_market_hours'] else 'green'}'>"
                     f"{c['drops_market_hours']}</td><td class='num'>{c['drops_outside']}</td><td class='num'>{c['longest_s']:g} s</td>"
                     f"<td class='num {'red' if c['no_data_s'] else ''}'>{c['no_data_s']:g} s</td><td class='brk'>{e(c['findings'])}</td></tr>" for c in rv.components],
                    "No disconnections recorded."))
    flagged = [x for x in rv.instruments if x["findings"]]
    h.append(f"<h2>Instruments with a finding <span class='muted'>({len(flagged)})</span></h2>")
    rows = []
    for x in flagged:
        fz = x["frozen_min"] or 0
        cls = "red" if fz >= s.frozen_red_min else "amber" if fz >= s.frozen_amber_min else "green"
        rows.append(f"<tr><td class='brk'><b>{e(x['instrument'])}</b><br><span class='muted'>{e(x['description'] or x['asset'])}</span></td>"
                    f"<td>{e(x['source'])}<br><span class='muted'>{e(x['service'])}</span></td><td>{e(x['desk'])}{' · critical' if x['critical'] == 'yes' else ''}</td>"
                    f"<td class='num {cls}'>{e(mins(fz) if fz else '—')}</td><td class='num'>{e(mins(x['max_gap_min']) if x['max_gap_min'] != '' else '—')}</td>"
                    f"<td class='num'>{'—' if x['p99_ms'] == '' else format(x['p99_ms'], ',.0f') + ' ms'}</td><td>{e(x['status'])}</td>"
                    f"<td class='num'>{x['reads_30d']}</td><td class='brk'>{e(x['findings'])}</td></tr>")
    h.append(_table(["Instrument", "Source", "Desk", "Longest frozen", "Longest gap", "Worst p99", "Status", "Reads (30 d)", "Findings"], rows,
                    "Every instrument is clean."))
    h.append("<p class='muted'>Every instrument is in instruments.csv, every server in components.csv and every desk in desks.csv.</p>")
    h.append("<footer class='muted'>Read from feed statistics, server logs and usage. The limits, market hours and desks are this organisation's own (settings.json).</footer></main></body></html>")
    return "\n".join(h)
