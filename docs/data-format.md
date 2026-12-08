# Data format

Everything is read from CSV files (comma or semicolon, UTF-8 or UTF-16) in one folder. Column names are matched
case-insensitively, and the usual alternatives are accepted. `instruments.csv` and `feed_stats.csv` are required:
each other file adds its checks. The source can be written as the platform or the product: `LSEG`, `Refinitiv`,
`RTDS`, `TREP` and `Elektron` are LSEG; `Bloomberg`, `B-PIPE` and `Server API` are Bloomberg. Numbers can use a
decimal point or a decimal comma (`1.5`, `1,5`); `1,240` is read as one thousand two hundred and forty.

## instruments.csv: one row per instrument a desk watches

| Column | Also accepted | Notes |
|---|---|---|
| Instrument | RIC, Ticker, Security, Item | Required. The RIC on LSEG, the ticker with its yellow key on Bloomberg (`EUSA10 Curncy`) |
| Source | Platform, Vendor | Required |
| Service | ServiceName | `ELEKTRON_DD`, `IDN_RDF`, `//blp/mktdata`: latency is grouped by service |
| Desk | Team | Unused subscriptions are reported desk by desk |
| Asset | AssetClass | |
| Underlying | Same as, Group | The same thing on both sources (`EUR 10Y swap` for `EURAB6E10Y=` and `EUSA10 Curncy`): finds data bought twice |
| Critical | Pricing | `yes` for what the pricer, the risk engine or the desk's quotes depend on: its findings are red |
| Hours | MarketHours | `07:00-22:00`; empty: `market_hours` in settings.json |
| StaleAfterMin | Stale after (min) | Minutes without an update before it is stale, for illiquid instruments; empty: `stale_gap_min` |
| Description | Name | |

## feed_stats.csv: one row per instrument and trading day

What the feed did with each instrument in its market hours. `python -m feedhealth stats ticks.csv --instruments instruments.csv`
writes this file from a capture of ticks (below); it can also come from your monitoring tool.

| Column | Also accepted | Notes |
|---|---|---|
| Date | Day | `2026-12-03` or `03/12/2026` |
| Instrument | RIC, Ticker | Joined to instruments.csv with the source |
| Source | Platform | |
| Updates | Ticks, Messages | Updates received in market hours |
| MaxGapMin | Max gap (min) | Longest time without an update in market hours, counting from the open and up to the close |
| FrozenMin | Unchanged (min) | Longest time in market hours with updates arriving but the same price (bid, ask and last) |
| P50Ms, P99Ms | LatencyP50Ms, Latency p99 | Latency from the exchange or contributor time to the desk, in milliseconds |
| Crossed | CrossedQuotes | Updates with the bid above the ask |
| Status | State, StreamState | `OK`, `Stale`, `Not found` or `Not entitled` at the end of the day. Only `OK` days count for frozen and stale prices |

## ticks.csv: one row per update (only for `feedhealth stats`)

| Column | Also accepted | Notes |
|---|---|---|
| Time | Timestamp, ReceivedAt | When the desk received it |
| Instrument, Source | RIC, Ticker; Platform | |
| Bid, Ask | BID, ASK, Offer | |
| Last | TRDPRC_1, LAST_PRICE, Price, Value | |
| LatencyMs | Latency | Optional |
| Status | StreamState | Optional |

A record with a contributor that stopped sending can keep sending refreshes with the old price: that is why a frozen
price is counted from the updates with the same price, not from missing updates.

## connections.csv: one row per disconnection (optional)

`scripts/Export-FeedLogs.ps1` writes it from the logs of the distribution servers or the consuming applications.

| Column | Also accepted | Notes |
|---|---|---|
| Start | Time, Timestamp | |
| Source | Platform | |
| Component | Server, Host | `ads-mad-02`, `bpipe-mad-01` |
| DurationS | Duration (s), Seconds | |
| Event | Type | `Disconnect`, `Restart` |
| Note | Message | |

Only drops in market hours (`market_hours`, weekdays) count. A drop is an outage when it lasts longer than
`failover_s` and no other server of the same source was up at the time. The servers of each source come from
`components` in settings.json, or from the ones in this file.

## usage.csv: who reads each instrument (optional)

From the usage report of the entitlement system (DACS for LSEG, EMRS for Bloomberg) or the applications' logs.

| Column | Also accepted | Notes |
|---|---|---|
| Instrument, Source | RIC, Ticker; Platform | |
| Desk | Team | |
| Consumer | User, Application | |
| Reads30d | Reads, Requests | Reads in the last 30 days |
| LastRead | Last read | |

An instrument is unused when nobody has read it in `unused_days`. When the same underlying is on both sources for a
desk and only one is read, the other one is a duplicate. Critical instruments are never reported as unused.

## settings.json

| Setting | Default | Meaning |
|---|---|---|
| organisation, review | | Name and date and time of the review |
| market_hours | `08:00-18:00` | For instruments without their own hours, and for the drops |
| stale_gap_min | 10 | No update for this long in market hours |
| frozen_amber_min, frozen_red_min | 30, 60 | Same price while updates arrive; red only on critical instruments |
| latency_p99_amber_ms, latency_p99_red_ms | 250, 1000 | p99 limits; red only on critical instruments |
| latency_days | 2 | Days over the limit before it is a finding; also the days compared for rising latency |
| latency_rise_pct | 50 | Rise of a service's median latency from the first days to the last |
| crossed_amber | 10 | Crossed quotes in the period |
| drops_red | 3 | Drops of one server in market hours that make it red |
| failover_s | 30 | An outage longer than this with no other server up |
| unused_days | 30 | |
| components | `{}` | `{"LSEG": ["ads-mad-01", "ads-mad-02"], "Bloomberg": ["bpipe-mad-01"]}` |
| score_amber, score_red | 95, 90 | |
| previous_score | | For the trend |
| owners, desk_owners | | Who gets each finding |

## The score and the result

The score is the share of instruments with no finding of their own: PRICE-FROZEN, PRICE-STALE, PRICE-NOTFOUND,
PRICE-CROSSED, LAT-HIGH, SUB-UNUSED or SUB-DUPLICATE. LAT-RISING and the CONN- findings do not count in the score.
The result is RED with any red finding or a score under `score_red`, AMBER with any amber finding or a score under
`score_amber`, and GREEN otherwise.

## Codes

| Code | Severity | When |
|---|---|---|
| PRICE-FROZEN | RED on a critical instrument over `frozen_red_min`, else AMBER | Same price over `frozen_amber_min` while updates arrive |
| PRICE-STALE | RED on a critical instrument, else AMBER | No update over the instrument's limit in market hours |
| PRICE-NOTFOUND | RED on a critical instrument, else AMBER | `Not found` or `Not entitled` on the last day |
| PRICE-CROSSED | AMBER | `crossed_amber` crossed quotes or more |
| LAT-HIGH | RED on critical instruments over the red limit, else AMBER | p99 over the limit on `latency_days` or more |
| LAT-RISING | AMBER | A service's median latency up `latency_rise_pct` |
| CONN-DROPS | RED at `drops_red` drops or more, else AMBER | Drops of a server in market hours |
| CONN-OUTAGE | RED | Drops with nothing to take over |
| CONN-SINGLE | AMBER | A source delivered through a single server |
| SUB-UNUSED, SUB-DUPLICATE | AMBER | Unused instruments, and the same data from two sources with one unread |
