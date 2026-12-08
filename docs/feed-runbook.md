# Running the feed health review

## Every week (30 minutes, before the open on Tuesday, with the market data team, infrastructure and a desk lead)

1. Build `feed_stats.csv` for the last five trading days (`python -m feedhealth stats ticks.csv --instruments data/instruments.csv --out data/feed_stats.csv`, or from your monitoring), export the disconnections with `scripts/Export-FeedLogs.ps1` and the usage from DACS and EMRS.
2. Run `python -m feedhealth review data/` and open `feed-pack.md`: the result, the decisions and the red findings first.
3. Frozen and stale prices on critical instruments first: they are what a trader quotes from.
4. Then the drops with nothing to take over, then latency, then the watch lists.
5. Send each owner their part of `actions.csv` and keep `previous_score` in `settings.json` for the next review.

## A frozen price

- Compare it with the other source or the contributor's own page at that time.
- Find out whether the contributor stopped publishing or the record kept being refreshed with the old value.
- Tell the desk which instrument and for how long, so they can check what was quoted from it.
- Alert on prices unchanged in market hours, not only on missing updates: a feed that sends the same price looks alive.

## A stale price or an instrument that no longer publishes

- An illiquid bond is not stale every half hour: give it its own limit (StaleAfterMin) so the alert means something.
- A matured bond or a rolled future stays in the pricer, the sheets and the watch list until somebody removes it: replace it with the new one in all three.
- "Not entitled" is an entitlement change: check DACS or EMRS and the entitlement review.

## A drop of a distribution server

- Read the server log and the vendor's status page for the times, and open a case with the vendor with them.
- A drop that another server took over is a warning; a drop with nothing to take over left the desks without prices.
- A source on a single server needs a second one, ideally on a second line: until then, the desks should know how to switch to the other source.
- Test the failover in market hours once a quarter, with the desks warned.

## Latency

- Compare the latency at the distribution server with the latency at the desk: if the server is already late, look at the line and the vendor; if not, at the application and the desktop.
- A median that keeps rising after a change (a restart, a new watch list) is the early warning.

## Watch lists

- What nobody has read in 30 days comes off the watch list after asking the desk; the packages behind it go to the entitlement review ([59-market-data-entitlement-review](https://github.com/inigogonzalezgarcia/59-market-data-entitlement-review)) before the vendor's cut-off.
- The same data on both sources is only worth paying for when both are read: one as the primary and the other as the fallback.
