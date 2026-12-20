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

Moved to the Windows producer (Dec 2026), so the raw data lands in the marketdata store
beside the other series, reaches the Mac with the store's own sync, and is backed up with
it. The VPS cron (`server-side/retail-social.cron`) is the old home, kept until the
Windows tasks have run a full week.

```mermaid
flowchart LR
  A[ApeWisdom<br/>wallstreetbets, stocks, investing,<br/>options, StockMarket] -->|daily 23:50 ET| DB[(working DB<br/>store/_raw/retail_social/<br/>not synced)]
  B[StockTwits streams<br/>SPY QQQ IWM NVDA SMH SOXL<br/>GLD TLT UUP USO BTC.X IBIT] -->|hourly| DB
  DB -->|nightly export| C[store/social/retail_social/<br/>ape.csv, stocktwits.csv]
  DB -->|Sunday 07:00 ET summarize| J[store/social/retail_social/<br/>weekly/WEEK.json]
  C --> S{{sync-store.cmd<br/>robocopy /MIR}}
  J --> S
  S --> M[Mac replica<br/>~/code/marketdata_store]
  M --> W[Sunday 09:00 ET weekly job<br/>consensus_gather.py reads WEEK.json]
  M --> K[marketdata_backup<br/>nightly]
```

| Path in `$MARKETDATA_STORE` | What | Synced |
|---|---|---|
| `_raw/retail_social/retail_social.sqlite` | the working DB the collector appends to | no (`_raw/` never leaves the producer) |
| `_raw/retail_social/retail_social.log` | the task log | no |
| `social/retail_social/ape.csv`, `stocktwits.csv` | every collected row, whole tables, rewritten nightly | yes |
| `social/retail_social/weekly/<week>.json` | the Sunday summary the weekly job folds in | yes |

The CSVs are the backed-up copy: ApeWisdom serves only the trailing 24 hours and
StockTwits only the newest posts, so neither can be fetched again later. They hold the
whole DB, so the DB can be rebuilt from them.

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

## Setup on the Windows producer

Stdlib only; any Python 3.10+ runs it, so the producer's cotdata or marketdata venv works.

1. Copy `server-side/windows/retail-social.cmd` and `register-retail-social.cmd` into the
   scheduler folder beside cotdata's `sync-store.cmd`, and fill the `REPLACE_WITH` markers
   (store path, python.exe, code root, scheduler folder).
2. Bring the VPS DB across once, so the weeks collected there are kept:
   `scp root@<vps>:/root/.local/share/consensus/retail_social.sqlite
   %MARKETDATA_STORE%\_raw\retail_social\` (stop the VPS cron first, or copy again after).
3. Test by hand: `retail-social.cmd stocktwits`, then `retail-social.cmd ape`; the log in
   `_raw\retail_social\` should show both counts above 0, and the CSVs should appear on
   the Mac under `~/code/marketdata_store/social/retail_social/`.
4. Run `register-retail-social.cmd` from an elevated prompt. Times are the box's local
   clock; they assume New York time.
5. Once the Windows tasks have run for a few days, remove the three retail lines from the
   VPS crontab.

The three tasks that sync write to the Mac's SMB share, so they need the stored credential
(cotdata `docs/SYNCING.md`, "Auth gotcha") when set to run while logged off.

The weekly job reads `~/code/marketdata_store/social/retail_social/weekly/<week>.json` and
falls back to `ssh $CONSENSUS_VPS cat /root/retail_social/<week>.json` only when the store
has no file for the week, so the switch needs no change on the Mac.

The Wednesday midweek check needs the week so far, which no saved summary holds. The
gatherer works it out on the Mac from the synced tables (`ape.csv`, `stocktwits.csv`,
loaded into a throwaway in-memory database and passed to the same `summarize`), and asks
the VPS only while those files do not exist. The tables are exported at 23:50 each night
and again by the `retail social midweek` task at 20:30 on Wednesday, so the 21:00 check
sees Reddit through Tuesday (Wednesday's snapshot is not taken until 23:50) and StockTwits
through Wednesday evening. `INDEX.md` in the gather folder names the newest day each feed
reaches and says STALE when the copy is more than a day behind.

## The old VPS setup

    crontab -l 2>/dev/null | cat - server-side/retail-social.cron | crontab -

Cron times are the VPS's local time (New York). Log: `/var/log/retail_social.log`. The DB
defaults to `~/.local/share/consensus/retail_social.sqlite` (`RETAIL_SOCIAL_DB` overrides).
