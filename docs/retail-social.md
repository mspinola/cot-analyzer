# Retail social collector (Reddit and StockTwits)

Feeds the "Retail social" camp of the weekly consensus snapshot
([consensus-publishing.md](consensus-publishing.md)) with numbers instead of news
write-ups about Reddit.

## Why not Reddit's own API

Reddit closed its Data API to new apps: it took no new access requests after
Oct 31, 2026, starts cutting off unregistered apps on Jan 12, 2027, and ends public access
in March 2027. Keyless `.json` reads return 403. So this reads two free feeds that need no
keys:

| Feed | What it gives | Lean? |
|---|---|---|
| [ApeWisdom](https://apewisdom.io/) `api/v1.0/filter/<subreddit>/page/<n>` | ticker mentions and upvotes per subreddit, trailing 24 hours | only indirectly: bull vs bear leveraged-ETF mentions |
| [StockTwits](https://stocktwits.com/) `api/2/streams/symbol/<SYM>.json` | the newest 30 messages per symbol, each optionally tagged Bullish or Bearish by its poster | yes, from the tags |

## Flow

```mermaid
flowchart LR
  A[ApeWisdom<br/>wallstreetbets, stocks, investing,<br/>options, StockMarket] -->|daily 23:50 ET| DB[(retail_social.sqlite<br/>on the VPS)]
  B[StockTwits streams<br/>SPY QQQ IWM NVDA SMH SOXL<br/>GLD TLT UUP USO BTC.X IBIT] -->|hourly| DB
  DB -->|Sunday 07:00 ET<br/>summarize| J[/root/retail_social/WEEK.json/]
  J --> W[Weekly snapshot job<br/>folds it into consensus/WEEK.json]
```

## What the summary holds

`scripts/retail_social.py summarize --week 2026-12-16` prints one JSON object:

- `stances`: rows ready for the snapshot's `stances` list, `group` "Retail social":
  - **StockTwits** per asset, from tagged messages. StockTwits leans bullish in an ordinary
    week (about two thirds of tags), so the score is measured from a net
    (bull − bear) / tagged of +0.30: within ±0.20 of it is 0, beyond is ±1, and beyond
    ±0.45 is ±2 only with 300+ tagged posts. No row under 100 tagged posts or with tags
    on fewer than 3 days (one day swings with that day's tape). In percent bullish: about
    55% to 75% is neutral; 75%+ leans bullish; under 55% leans bearish; ±2 needs roughly
    under 43% or over 88% on a big sample.
  - **Reddit** for US equities and AI / semis, from bull-ETF vs bear-ETF mentions (TQQQ,
    UPRO, SPXL vs SQQQ, SPXU, SPXS; SOXL, NVDL vs SOXS, NVDS). Bull share 85%+ is +2,
    70%+ is +1, over 50% is 0, over 35% is −1, else −2. Needs 15 mentions and 3 days.
- `bullets`: the retail box's Reddit lines (WallStreetBets vs the investor subs, where
  attention went, what is rising, any non-neutral lean).
- `details`: four tables for the folded Details section (most-mentioned tickers with the
  change on last week, WallStreetBets' top ten beside the other subs' top ten, attention
  by asset, the lean table). WallStreetBets is about 80% of all mentions, so the combined
  ranking is mostly its view; the side-by-side keeps the investor subs visible.
- `coverage`, `sources`: days and counts read, and the two source links.

The thresholds are constants at the top of `src/retail_social.py`; the summary shows the
raw counts next to each call, so a week's scorer can overrule a call that looks wrong.

The three-day rule counts **collection days** (the day a poll brought a post in), not
the posts' own dates: a quiet symbol's first poll returns posts from several days. When
the symbols inside an asset disagree by 25 points or more (NVDA against SMH), the lean
table names each. Reddit counts drop words ApeWisdom mistakes for tickers
(`NOISE_TICKERS`: DTE, ET, ALL, IT, ON, YOU and the like) and merge share classes
(`TICKER_ALIAS`: GOOG into GOOGL).

Limits worth knowing: StockTwits keeps only what each poll sees (about 90 messages per
symbol per pass), so busy symbols like SPY are sampled, not counted. ApeWisdom's ticker
matching has false positives on words (ALL, IT, ON, YOU, DTE).

## Setup on the VPS

Stdlib only; the system `python3` runs it. The DB defaults to
`~/.local/share/consensus/retail_social.sqlite` (`RETAIL_SOCIAL_DB` overrides) and stays
out of this public repo.

    cd /root/trading_workspace/cot-analyzer && git pull --ff-only
    python3 scripts/retail_social.py collect          # first pass; check both counts are > 0
    crontab -l 2>/dev/null | cat - server-side/retail-social.cron | crontab -

Cron times are the VPS's local time (New York), so the summary lands Sundays at 7 AM ET.

Log: `/var/log/retail_social.log`. A `403` line for StockTwits means it is blocking the
VPS's address; run the collector from the Mac instead (same commands, launchd or cron).
