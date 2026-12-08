# Market Data Feed Health

The question for the weekly review of a trading floor's market data: are the prices on the desks' screens live, and
will they still be there if a server drops? It reads, for the last trading days, what the LSEG RTDS and Bloomberg
B-PIPE feeds did with every instrument the desks watch, the drops of the distribution servers and who reads each
instrument, and puts together:

- **Frozen and stale prices:** instruments whose price stays the same for an hour while updates keep arriving, instruments with no update for too long in market hours, instruments that no longer publish or are not entitled, and crossed quotes.
- **Latency:** instruments with a p99 over the limit, and services whose latency is rising.
- **Disconnections:** drops of the distribution servers in market hours, drops with nothing to take over, and sources on a single server.
- **Unused subscriptions:** instruments on each desk's watch list that nobody reads, and the same data taken from both sources and read from one.

Every finding has an owner and a due date, the share of instruments with nothing to fix is the **score**, the choices
(fix the frozen and stale prices before the open, replace what no longer publishes, stop the drops and give every
source a second server, bring latency back under the limit, take what nobody reads off the watch lists) become
**decisions**, and `feed-pack.md` is the page for the review.

Python 3.10+, standard library only. It runs with fictional demo data out of the box. A converter turns a capture of
ticks into the daily statistics, and a read-only PowerShell script takes the disconnections from the server logs.

It sits next to [59-market-data-entitlement-review](https://github.com/inigogonzalezgarcia/59-market-data-entitlement-review),
for who can see which data and what it costs, and [60-fix-session-health](https://github.com/inigogonzalezgarcia/60-fix-session-health),
for the order sessions.

![Report generated from the demo data](docs/report.webp)

## Why

A market data feed rarely goes silent. It goes wrong in ways that look fine on the screen:

- a contributor stops updating a swap rate, the record keeps being refreshed with the same price, and the screen looks live for three hours;
- a bond matures and stays in the pricer, the sheets and the watch list, asking for an instrument that no longer exists;
- the Bloomberg server drops four times in a week, reconnects on its own each time, and nobody notices that there is no second one to take over;
- the latency of a service rises a little every day after a change, until the FX desk sees spot more than a second late;
- each desk keeps instruments on its watch list that nobody has opened in months, and pays for some of them twice.

The review reads all of it together, and turns it into a short list of decisions. The limits are in `settings.json`;
the rules are in `feedhealth/checks.py`.

## What it checks

| Area | Code | Finding | Severity |
|---|---|---|---|
| Frozen and stale prices | PRICE-FROZEN | The same price for 30 minutes or more in market hours while updates keep arriving | RED on a critical instrument over 60 minutes |
| Frozen and stale prices | PRICE-STALE | No update for 10 minutes in market hours, or the instrument's own limit | RED on a critical instrument |
| Frozen and stale prices | PRICE-NOTFOUND | "Not found" (matured, rolled, withdrawn) or "Not entitled" on the last day | RED on a critical instrument |
| Frozen and stale prices | PRICE-CROSSED | 10 or more quotes with the bid above the ask | AMBER |
| Latency | LAT-HIGH | p99 over 250 ms on two days or more | RED on critical instruments over 1,000 ms |
| Latency | LAT-RISING | A service's median latency up 50 % from the first days to the last | AMBER |
| Disconnections | CONN-DROPS | Drops of a distribution server in market hours | RED at 3 or more |
| Disconnections | CONN-OUTAGE | Drops longer than 30 s with no other server of the source up: the desks had no data | RED |
| Disconnections | CONN-SINGLE | A source delivered through a single server | AMBER |
| Unused subscriptions | SUB-UNUSED, SUB-DUPLICATE | Instruments nobody has read in 30 days, by desk; the same underlying on both sources with one unread | AMBER |

The limits are this tool's example of an organisation's own, not a standard. [docs/data-format.md](docs/data-format.md) has every rule, column, setting and how the score is calculated.

## Outputs

| File | What |
|---|---|
| `report.html` | Score with its trend, tiles, decisions, every finding by area, the desks, the distribution servers and the instruments with a finding |
| `feed-pack.md` | One page for the review: result, decisions, red and amber findings, desks, servers, headlines |
| `instruments.csv` | Each instrument with its source, service, desk, updates, longest gap, longest frozen price, worst p99, status, reads and findings |
| `components.csv`, `desks.csv` | Each distribution server with its drops and time with no data; each desk with its instruments and findings |
| `findings.csv`, `actions.csv` | Every finding with severity, owner and due date; the same as actions with a reference and a done column |

## Try it

```bash
git clone https://github.com/inigogonzalezgarcia/75-market-data-feed-health.git
cd 75-market-data-feed-health
python -m feedhealth demo
```

Open `output/report.html` and `output/feed-pack.md`.

### The demo data

The demo is a made-up broker, Woodgrove Securities, with its trading floor in Madrid, reviewing its market data feeds
on Tuesday 8 December 2026 at 07:30, before the open, for the five trading days from Tuesday 1 to Monday 7 December:
195 instruments on six desks (rates, government bonds, credit, equities sales, FX and risk), 151 on LSEG RTDS through
two distribution servers and 44 on Bloomberg B-PIPE through one, 19 of them critical; 975 days of feed statistics, 8
disconnections and 290 rows of usage.

Everything is fictional: the company, the figures and the prices (the instrument codes follow the vendors' formats
but the data is made up). The problems are placed on purpose:

- **Frozen and stale prices:** the 10-year euro swap on LSEG, critical for the rates desk, kept the same price for 3 hours and 4 minutes on Thursday while 1,240 updates arrived; the Spanish 10-year benchmark had no update for 23 minutes on Wednesday; two thin corporate bonds over their own 30-minute limit; an iTraxx index and VSTOXX frozen for under an hour; a Spanish bond that matured on 30 November and a corporate bond that was called, both "Not found"; a forward the FX desk is no longer entitled to; EUR/GBP with 23 crossed quotes.
- **Latency:** EUR/USD and GBP/USD spot, critical, up to 1.5 seconds at p99 on three and two days; six equities on Bloomberg over 250 ms; the median of the LSEG service up 66 % since the second server's restart on Thursday.
- **Disconnections:** the only Bloomberg server dropped four times in market hours, 261 seconds with no Bloomberg data in total; the second LSEG server dropped twice and the first one took over.
- **Unused subscriptions:** 18 instruments nobody has read in 30 days on four desks, and five Bloomberg instruments the rates and government bonds desks also take from LSEG and never read.

The result: **RED**; 154 of 195 instruments (79.0 %) with nothing to fix, 7.2 points down on the last review; 6 red and
17 amber findings and 5 decisions.

## Use it with your own data

1. Build the inputs (read-only):
   - `instruments.csv`: the watch list of each desk, from your subscription lists or the applications' configuration;
   - `feed_stats.csv`: from a capture of the ticks the desks received,
     ```bash
     python -m feedhealth stats ticks.csv --instruments data/instruments.csv --out data/feed_stats.csv
     ```
     or from your monitoring tool with the same columns;
   - `connections.csv`: from the logs of the distribution servers or the consuming applications,
     ```powershell
     .\scripts\Export-FeedLogs.ps1 -Path D:\logs\bpipe -Source Bloomberg -Component bpipe-mad-01 -Since 2026-12-01 -Out data\connections.csv
     ```
   - `usage.csv`: from the usage reports of DACS and EMRS, or the applications' logs.
2. Write `data/settings.json` (market hours, limits, servers of each source, owners of each desk), then build the outputs:
   ```bash
   python -m feedhealth review data/
   ```

The PowerShell script only reads log files, but log formats change between products and versions, and it has not
been run against every installation: run it on a day you know and compare before relying on it.
[docs/feed-runbook.md](docs/feed-runbook.md) has the weekly cycle and what to do with a frozen price, a stale or
missing instrument, a drop, latency and the watch lists.

The inputs contain what each desk watches and who reads it. Keep them inside your organisation:

- real files at the top level (`instruments*.csv`, `feed_stats*.csv`, `connections*.csv`, `usage*.csv`, `ticks*.csv`, `settings.json`, `data/`, `logs/`) and the `output/` folder are excluded from Git by `.gitignore`;
- only the fictional files in `sample_data/` are committed;
- nothing connects to the vendors' platforms: the tool reads files.

## Tests

```bash
pip install -r requirements-dev.txt
python -m pytest -q
```

GitHub Actions runs them on Python 3.10 and 3.12 on every push, checks that the committed sample data is what the simulator writes, and keeps the demo report and a screenshot as build artifacts.

13 tests: sources, hours, numbers, states and percentiles; a clean feed with no findings; frozen prices, critical or not and only on live days; stale prices with an instrument's own limit; instruments not found or not entitled; crossed quotes; high and rising latency; drops in and out of market hours, outages and single servers; unused and duplicated subscriptions; ticks to daily statistics; other column names; the demo end to end; and a deterministic demo.

## Next steps

- Run it every week before the open, and keep the score as `previous_score`.
- Send each owner their part of `actions.csv`.
- Feed the unused and duplicated instruments into the entitlement review before the vendors' cut-off.
- Alert in real time on frozen prices of critical instruments, with the same rule, from the monitoring tool.

## Background

Built from my work on trading floor technology:

- LSEG RTDS / TREP and Bloomberg B-PIPE / Server API;
- FIX connectivity for electronic trading;
- working inside a rates desk, next to the short end, long end and basis teams;
- monitoring with Grafana, SolarWinds and Elasticsearch, Logstash and Kibana.

Written from scratch with fictional data; no employer data, systems or exports are used.

## Customisation and contact

Want this adapted to your environment? For example:

- your own watch lists, market hours, limits and desks;
- the statistics straight from your monitoring tool or tick store;
- real-time alerts on frozen prices of critical instruments;
- the pack in your team's wiki or ticketing tool.

Get in touch:

- Website (contact form): [inigogonzalezgarcia.github.io](https://inigogonzalezgarcia.github.io/about.html#contacto)
- LinkedIn: [linkedin.com/in/igonzalez93](https://www.linkedin.com/in/igonzalez93)

## License

MIT
