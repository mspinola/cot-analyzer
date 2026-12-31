# The consensus snapshot site (consensus.bluemagicai.com)

A monitor site (Monitors → Consensus → Consensus Snapshot, and "Consensus" in every
monitor page's header row) that answers, once a week: what do the average investor and
the financial media think, and what is driving that story? It reads about 40 voices in
five camps: newsletters (42 Macro included), mainstream media, popular YouTube, TV and
podcasts (CNBC Fast Money first), and retail surveys and social. Three of them are also
called out in the fades card (Dan Nathan, Anthony Pompliano, Gareth Soloway); everywhere
else they are sources like any other.

Like surveys. and internals., it is a static site of its own: this repo renders it
(`src/consensus_page.py`), dbmf-tracker's `deploy/publish_pages.py --key consensus`
pushes it to the public `mspinola/consensus-dashboard` GitHub Pages repo, and the app's
`/consensus` 301s there.

## How a week gets onto the site

```mermaid
flowchart LR
  subgraph Weekly job [Weekly snapshot job, outside this app]
    A[Newsletters, Substack RSS] --> X
    B[Fast Money transcripts, podcast feeds] --> X
    C[YouTube, X, Reddit] --> X
    D[AAII, NAAIM, BofA FMS, paid PDFs on the Mac] --> X
    X[Read and score each source<br/>stance -2..+2 per asset]
  end
  X --> J[consensus/YYYY-MM-DD.json]
  J --> PR[Pull request to cot-analyzer]
  PR -->|merge to main| M[origin/main]
  M -->|cron :25 hourly on the VPS<br/>publish_consensus.sh fetches main| R[export_consensus_page.py<br/>index.html + week-DATE.html]
  R -->|publish_pages.py --key consensus| G[consensus-dashboard repo<br/>GitHub Pages]
  G --> S[consensus.bluemagicai.com]
```

Reddit and StockTwits numbers for the retail social camp come from a collector on the VPS
([retail-social.md](retail-social.md)); its Sunday summary has stance rows, bullets and
Details tables ready to fold into the week's file.

1. The weekly job writes `consensus/<week>.json`, where `<week>` is the date the week
   ends, and opens a pull request with that one file. The PR's tests render every
   committed week (`test_the_committed_weeks_render`), so a malformed file fails CI.
2. Merge it. Within the hour the VPS cron job fetches `origin/main`, renders the weeks in
   its `consensus/` folder and publishes them; no `git pull` is needed (it falls back to
   the checkout's files if the fetch fails, and `--local` renders the checkout's on
   purpose). Run `scripts/publish_consensus.sh` by hand to skip the wait.
3. The site: `index.html` is the newest week, `week-<date>.html` each older one,
   `timeline.html` the year page (below), and a
   "Week 51 – Dec 16, 2026" dropdown on every page (the ISO week number of each snapshot's date) reaches all
   of them. Every run publishes every week (the publisher force-pushes exactly the files
   it is given), and old week files are never deleted, so the history keeps itself.

The publish adds what it adds to every monitor: noindex and robots.txt, GoatCounter under
`/consensus`, and the view beacon `p=consensus` (allowlisted in `routing.EXTERNAL_PAGES`;
the older-week pages report under their own file names, which the allowlist does not
know, so only the newest week is counted).

**The repo and the site are public.** Paid sources are paraphrased in a line or two,
never quoted at length or attached.

## The daily media collector

Some voices only talk: podcasts with no transcript (CNBC Halftime, Mad Money, Squawk Pod,
Barron's Live and Streetwise, WSJ Take On the Week, FT Unhedged, Schwab On Investing, Motley
Fool, Reuters Morning Bid, Eisman) and YouTube channels. `scripts/consensus_media.py collect`
turns them into text a little at a time on the always-on Windows producer, into the
marketdata store, so the Sunday and Wednesday jobs on the Mac only read.

```mermaid
flowchart LR
  subgraph W[Windows producer, 02:30 and 19:30 daily]
    A[audio feeds<br/>up to 6 new episodes a pass] -->|faster-whisper| T1[audio/KEY.txt]
    Y[YouTube channels and guest hosts<br/>up to 20 videos a pass, 8 s apart] -->|captions| T2[captions/VIDEO.txt]
  end
  T1 --> S[(store/social/consensus_media)]
  T2 --> S
  S -->|sync-store.cmd| M[Mac replica]
  M --> G[consensus_gather.py<br/>reads the store first]
  G -->|only what is missing| F[Mac fallback<br/>mlx-whisper, paced captions]
```

| Path in `$MARKETDATA_STORE` | What | Synced |
|---|---|---|
| `social/consensus_media/audio/<key>.txt` | one episode's transcript; key is a hash of the audio URL | yes |
| `social/consensus_media/captions/<video id>.txt` | one video's captions; an empty file means it has none | yes |
| `social/consensus_media/index.tsv` | one line per file: when, kind, key, voice, date, title, link | yes |
| `social/consensus_media/_state/` | the collector's notes (YouTube channel ids) | yes |
| `_raw/consensus_media/consensus_media.log` | the task log | no |

Why daily and why there: a week of the audio feeds is roughly 20 hours of audio, which
is over an hour even on the Mac's GPU; YouTube refuses an address that asks for dozens of
captions at once (the Mac was blocked on Dec 20, 2026, after about 45 requests in a few
minutes) and a busy channel's feed only holds its newest 15 uploads. A few requests a
day avoids both. A refusal or a missing package is logged and the pass still exits 0; the
next pass tries again. The transcripts are working files for the scorer and are never
published or committed.

Setup on the Windows producer (same pattern as `docs/retail-social.md`):

1. In the producer's Python: `pip install faster-whisper youtube-transcript-api`
   (faster-whisper brings its own audio decoder; no ffmpeg needed).
2. Copy `server-side/windows/consensus-media.cmd` and `register-consensus-media.cmd` into
   the scheduler folder beside `sync-store.cmd` and fill the `REPLACE_WITH` markers.
3. Time one episode before trusting the schedule:
   `consensus-media.cmd --no-captions --max-audio 1`, then read the log line. The first
   run downloads the model (about 1.6 GB). If an episode takes much more than its own
   length, set `CONSENSUS_FASTER_WHISPER_MODEL=small.en` in the `.cmd`.
4. `consensus-media.cmd --no-audio --max-captions 3` to check captions from that address.
5. Run `register-consensus-media.cmd` from an elevated prompt.

`python scripts/consensus_media.py status` says what the store holds.

## The weekly job

Runs on Matt's Mac as a Claude Desktop **local scheduled task**, Sundays at 2 PM ET,
after the retail summary (7 AM ET). Weeks run Monday to Sunday and are named for the
Sunday (weeks up to 2026-12-16 ended on a Wednesday). It has to be the Mac: the paid 42 Macro and Howell files, the
AAII and NAAIM store, the Chrome sign-ins (audioscrape transcripts, X) and the ssh key to
the VPS are all there, and a cloud task reaches none of them. If the Mac sleeps through
the time, Desktop runs it once on wake; the job files a late run under the Sunday just
gone and stops if the week has already passed.

```mermaid
flowchart LR
  T[Desktop scheduled task<br/>Sun 2 PM ET] --> S[.claude/skills/consensus-weekly]
  S --> G[scripts/consensus_gather.py<br/>RSS, YouTube feeds, paid files,<br/>AAII/NAAIM store, VPS retail summary]
  G --> W[~/.cache/consensus-weekly/WEEK/<br/>INDEX.md + one file per voice]
  W --> C[Claude reads, plus Chrome:<br/>Fast Money transcripts, Quiver CNBC picks,<br/>Nathan's disclosures, X]
  C --> J[consensus/WEEK.json<br/>stances scored -2..+2]
  J --> K[scripts/consensus_check.py]
  K --> PR[PR on consensus/week-WEEK<br/>Matt merges]
```

- `config/consensus_sources.toml`: the 48 voices, each with its camp, callout flag and how
  it is read (feeds, YouTube handles, paid files, browser pages, searches). Stance rows
  use these names exactly. Voices who mostly appear on other people's shows (Lyn Alden,
  Luke Gromen, Michael Howell, Gareth Soloway) also carry `guest` names: the gatherer
  pulls this week's uploads from the interview shows under `[guests] hosts` once and
  files any upload whose title names the guest with that voice. Bloomberg and Wall
  Street Week carry `podcasts`: Bloomberg's free podcast feeds (Surveillance, Daybreak US
  Edition, Bloomberg Intelligence, Odd Lots, Wall Street Week) publish a transcript with every episode, and the
  gatherer saves those for the Sunday run (the week) and the Wednesday check (Monday to
  Wednesday). They stay in `~/.cache`; the page carries only the scored read.
  YouTube voices get the same treatment from captions: the gatherer reads the captions of
  each voice's newest long videos (`youtube-transcript-api`, the `consensus` extra in
  `pyproject.toml`), paced (45 requests a run, four seconds apart, each video once) because YouTube blocks
  an address that asks faster, and stops for the run if YouTube refuses. Podcasts with no
  transcript at all (the CNBC shows, Barron's, WSJ Take On the Week, FT Unhedged, Schwab, Motley Fool, Reuters
  Morning Bid, Eisman; `audio` in the source list) are transcribed by the daily collector,
  or on the Mac with `mlx-whisper` when it has not got to them, once per episode, cached in `~/.cache/consensus-weekly/audio`.
- `scripts/consensus_gather.py`: the mechanical half. No scores, nothing committed; its
  output (including licensed survey numbers) stays in `~/.cache`.
- `.claude/skills/consensus-weekly/SKILL.md`: the runbook the task follows: rules, the
  reading order, the scoring rubric, the file's sections, the PR.
- `config/consensus_stories.toml`: the story ids in use, so a week reuses an id instead
  of renaming last week's story (the year page joins weeks by id).
- `scripts/consensus_check.py`: the gate before the PR (and in CI through
  `tests/test_consensus_check.py`): schema, stance range, camps, table widths, no HTML or private links, and **no scoreboard cell whose
  words contradict its camp's average score**.

## One-time setup

On GitHub: create the PUBLIC repo `mspinola/consensus-dashboard` (empty), then in
Settings → Pages serve the `main` branch root. The first publish writes the `CNAME`
(`consensus.bluemagicai.com`, which the DNS record already points at GitHub Pages);
then tick "Enforce HTTPS" once the certificate is issued.

On the VPS:

    cd /root/trading_workspace
    git -C cot-analyzer pull --ff-only
    git -C dbmf-tracker pull --ff-only          # the header row with Consensus in it
    cd /root && git clone git@github.com:mspinola/consensus-dashboard.git
    /root/trading_workspace/cot-analyzer/scripts/publish_consensus.sh --dry-run
    /root/trading_workspace/cot-analyzer/scripts/publish_consensus.sh
    crontab -l 2>/dev/null | cat - /root/trading_workspace/cot-analyzer/server-side/publish-consensus.cron | crontab -
    systemctl restart cot-analyzer               # the menu entry, the /consensus redirect, the beacon key

Log: `/var/log/publish_consensus.log`. `export-consensus: no weeks` means `consensus/` is
empty on the checkout; the published site is left as it was.

## Midweek check

A second, much lighter job runs on the Mac on **Wednesdays at 9 PM ET**
(`.claude/skills/consensus-midweek/SKILL.md`). It reads Monday-to-Wednesday coverage and
writes `consensus/midweek/<date>.json`: which of Sunday's calls have moved, what held, and
what to watch into the weekend. It opens a pull request like the weekly job, then merges it
itself once CI passes (the Sunday snapshot still waits for Matt).

```mermaid
flowchart LR
  S[Sunday 2 PM ET<br/>full snapshot, scored] --> P[consensus/WEEK.json]
  W[Wednesday 9 PM ET<br/>midweek check, not scored] --> M[consensus/midweek/DATE.json]
  P --> Page[Sunday's page]
  M -->|one card under the bottom line| Page
  P --> Year[Year page: one entry per week]
  W -. keeps its gather folder .-> S
```

- It is **not a week**. It has no stance rows and no stories, gets no page of its own, and
  the year page and the week dropdown never see it (they read `consensus/*.json` only).
- The page draws it as a "Midweek check" card under the bottom line of the week named in
  `since`, and says in the card that it is a partial read. Everything else on the page is
  still Sunday's. When the next Sunday publishes, the card stays on the older week's page.
- A call counts as moved only on three or more voices pointing a different way. Three
  days is a thin sample, so most weeks show zero to two changes.
- AAII (Thursday morning) and NAAIM (about noon Thursday) are not fresh on a Wednesday
  night, so the midweek check leaves the surveys alone.
- `scripts/consensus_gather.py --midweek` gathers the days since Sunday into
  `~/.cache/consensus-weekly/midweek-<date>/`. Sunday's gather lists that folder in its
  `INDEX.md`, so headlines that the short feeds have dropped by Sunday are still read.

| Key | Shape | Drawn as |
|---|---|---|
| `date`, `since` | the check's date (the file name) and the Sunday week it follows | card title; which page carries the card |
| `period` | text, "Dec 21–23, 2026" | the card's note |
| `summary` | text, required | first line of the card |
| `changes` | `[{asset, was, now, why}]`, `[]` when nothing moved | table: Asset, Sunday, Midweek, What changed |
| `holding` | text | "Holding:" line |
| `watch` | up to three dated bullets | bullets |
| `read`, `of` | voices read, voices on the list | the card's note |

`scripts/consensus_check.py consensus/midweek/<date>.json` gates it: `since` must be a
committed week one to six days earlier, every `asset` must have been scored that week, and
each `was` must match the call the page computed for Sunday.

## The weekly email

Each new week is also mailed, once, to the consensus mailing list: the short version of
the page (bottom line, the call on each asset, what is driving the story, the herd as one
trader, catalysts) with a button to that week's own page. The rest stays on the site.

```mermaid
flowchart LR
  P[publish_consensus.sh<br/>hourly cron] -->|publish succeeded| S[send_consensus_email.py]
  S -->|newer week than the ledger?| E[consensus_email.edition]
  E --> O[operator copy<br/>RECEIVER_EMAIL_USER]
  E --> L[confirmed consensus subscribers<br/>each with own unsubscribe link]
  F[bluemagicai.com/subscribe/consensus] -->|double opt-in| L
```

- **The email** is `src/consensus_email.py`, rendered from the same week file and helpers
  as the page. Inline styles, solid colours, no images, dark like the page. Each email
  links `week-<date>.html`, which the site now also writes for the newest week (a copy of
  `index.html`), so an old email keeps opening its own week.
- **The send** is `scripts/send_consensus_email.py`, run by `publish_consensus.sh` after
  each successful publish (never on `--dry-run` or `--local`). Off unless
  `CONSENSUS_EMAIL=1` in `.env`. It mails a week once, records it in
  `consensus_email.json` beside the subscriber DB, and the first run after enabling seeds
  that ledger WITHOUT sending, so the next new week is the first one mailed. A failed send
  is retried by the next hourly run. It reads only the mail variables from `.env`.
- **The list** is the `consensus_subscribers` table in the same `subscribers.db` as the
  COT email's list, independent of it (an address on both has two subscriptions and two
  tokens). Signup is `https://bluemagicai.com/subscribe/consensus` (linked from every
  week's header and the email footer): confirm-by-email first, an unsubscribe link and a
  List-Unsubscribe header in every email. Links carry `list=consensus`; links without a
  list mean the COT list, so every email already sent keeps working.

By hand, from the repo root:

```bash
PYTHONPATH=src .venv/bin/python scripts/send_consensus_email.py --preview /tmp/email.html
PYTHONPATH=src .venv/bin/python scripts/send_consensus_email.py --send-now   # operator only
```

## The file

One object; `schema` is 1. Only `schema`, `week` and `bottom_line` are required; every
other section is drawn when present and skipped when not, so a thin week still renders.

**Page order.** The page opens with the landing: bottom line (text only),
what's driving the story, and the herd as one trader. Under a "The detail" divider come
the favorite fades, agreement (with the camp columns), camp by camp, Ags, surveys, numbers and catalysts,
details and coverage (`SECTIONS` in `src/consensus_page.py`; Matt's order, Dec 17, with
Ags above the surveys from Dec 23). A
pinned bar under the title links to each of those sections and to the year page. The
surveys comparison, key numbers, catalysts, details and coverage start folded; a click on the title, a jump-bar
link or Export PDF opens them.

| Key | Shape | Drawn as |
|---|---|---|
| `week` | `"2026-12-16"`, equal to the file name | the archive link |
| `period`, `built_from` | text | header, right side |
| `bottom_line` | text | first card |
| `beside` | `{intro, tiles: [{name, read, note, link?}], note}` | "Commentary vs surveys and Wall Street": the computed media read on `focus_asset`, then these tiles (one investor-surveys tile for AAII and NAAIM, in words with a `link` to sentiment.bluemagicai.com where the numbers live; Wall Street targets; the week's Idea Farm digest of Wall Street research, when it arrived; and any one-off survey published that week, such as the Spectra Markets reader survey). Shown after camp by camp, beside the headline score and never in it |
| `drivers` | `{intro, table}` | "What's driving the story" |
| `herd_trader` | `{summary, table, bullets, note}` | "If the herd were one trader". The Conviction column is filled on the page from the stance rows of the asset the Position cell names (70% on one side High, 55% Medium, else Low; under five sources Thin) |
| `stances` | list of `{source, group, asset, stance}`, stance an integer -2..+2. Optional `basis: "headlines"` on a row scored from headlines or titles alone: it counts the same and is drawn hollow with a "headlines" tag | three charts, below |
| `agreement_note` | text | caveat under the agreement chart |
| `focus_asset` | text, default `"US equities"` | which asset the per-source chart shows |
| `scoreboard` | table, optional `note`, plus `row_assets` (per row, the `stances` asset it covers, or null) and `camp_groups` (camp column header → `group`) | the camp columns of the Agreement table (there is no separate scoreboard section): each camp's written call, with that camp's mean score and source count under it (no cell colour and no bar; every call gets a small muted dot, "No read" and neutral calls are greyed, a bracketed "(Nathan only)" is printed small under the call; Matt, Dec 17). The reading notes sit under a "How to read this" fold. A row with a null asset (Fed policy) is printed as a line under the table. The `Consensus call`, `Agreement` and `Why` columns are still written and checked, but only the camp cells are drawn |
| `camps` | list of `{name, lean, bullets?, table?, link?}`, link `{label, url}` | one box per camp, link at its foot |
| `fades` | `{intro, table, bullets}` | the fades card |
| `ags` | `{intro, usda: {date, next}, funds_date, funds_prev, crops: [{crop, price, usda, analysts: [{name, show, lean, view}], funds: {net, change, low, high}}], bullets, links, note}` | "Ags: corn, soybeans and wheat", before the surveys (below). Beside the score, never in it |
| `numbers` | table | key numbers |
| `catalysts` | list of text | next week's catalysts |
| `details` | list of tables with `title` | folded supporting tables |
| `source_links` | `{source: url}` | links the names in the computed "Every score, by source" fold, first under Details |
| `stories` | list of `{id, title, emoji?, theme, mood, voices, of, line?}` | not on the weekly page: the year page, below |
| `coverage` | table, optional `note` | which voices were read |
| `sources` | list of `{label, url?}` | footer |

A *table* is `{"columns": [...], "rows": [[...], ...]}` of plain strings. Text is
escaped, so no HTML in the file. A bullet that starts with a short `Label:` gets the
label in bold.

**What the page computes** from `stances`, so the charts and the scoreboard always agree:

- *How much the herd agrees*: per asset, bull / neutral / bear counts as a stacked bar
  and the majority side's share. Under 55% on one side reads "Split"; an asset with fewer
  than five sources is greyed and listed last. Every source counts at its own stated view.
- *Where each source stands on* `focus_asset`: one bar per source from the centre line, grouped
  by camp.
- *Every score, by source*: one row per source with each asset's score, so any call on
  the page can be checked.
- *Camp cells of the Agreement table*: the mean stance per asset and camp, printed with
  the source count under each written call. The cells are not coloured.

`group` should be one of `Mainstream media`, `Newsletters`, `YouTube`,
`TV and podcasts`, `Retail social` (that is the display order; any other camp name
is drawn last).

## The Ags section

Three reads of the grain markets side by side (Matt, Dec 22, 2026). None of the scored
voices covers agriculture, and a few grain specialists are not the crowd this page measures,
so the section has no stance rows and the checker fails a week that scores one of them. The
analysts are the `[[ags]]` entries in `config/consensus_sources.toml`; each has a lean
(bullish, neutral, bearish) per crop. The page shows the count, and a click on it opens the
analysts' lines (Export PDF opens them all).

```mermaid
flowchart LR
  U[USDA WASDE<br/>monthly] --> A
  F[(cotdata store<br/>CFTC disaggregated)] -->|consensus_gather.py: ags.md| A
  P[Podcasts with transcripts<br/>Vaclavik, Commodity Week] -->|consensus_gather.py: voices/| A
  K[Read in the browser<br/>Braun, Castle, Market to Market] --> A
  A[ags section of the week's file] --> T[one row per crop<br/>USDA, funds, analysts]
  S[scored voices] --> H[headline consensus]
  A -. never .-x H
```

The fund cell is drawn from four numbers per crop: managed money's net position in futures
and options combined, its change since the report a week before, and the lowest and highest
net of the last 156 weekly reports. Since December 16, 2026 the CFTC also publishes a Monday
snapshot. The section keeps to the weekly series unless a Monday snapshot is newer than every
weekly report out by that Sunday, as when a holiday holds up the Friday release; then it shows
the Monday one against the Monday before it (`cot_reports` in `scripts/consensus_gather.py`).
The dollar index row on the outlook page follows the same rule. Wheat is Chicago (SRW).

## The year page: the stories that lasted

`timeline.html` (and `timeline-YYYY.html` for each older year) shows a year of consensus
stories at a glance. Every weekly page links to it from its snapshot row ("The year in
stories"), and it links back. `src/consensus_timeline.py` renders it from the `stories`
lists of every week on file; nothing is stored between runs.

```mermaid
flowchart LR
  W1[week 1 stories] --> J
  W2[week 2 stories] --> J
  W3[week 3 stories] --> J
  R[config/consensus_stories.toml<br/>the ids in use] -. checker: reuse ids .-> W3
  J[join by story id] --> P{told in 3 of 4<br/>consecutive weeks?}
  P -->|yes| B[a bar on the timeline]
  P -->|two weeks running, newest week| O[dashed: on watch]
  P -->|no| D[a grey dot: did not stick]
```

**A week's `stories`**: the handful of narratives the crowd was telling that week, the
drivers first. Up to ten, each told by at least three voices.

| Field | Example | What it does |
|---|---|---|
| `id` | `hawkish-fed` | joins this week to the others. From `config/consensus_stories.toml`; reuse the id while it is the same story, whatever this week calls it |
| `title`, `emoji` | `Hawkish Fed`, 🦅 | the bar's label; the newest week's wording is shown |
| `theme` | `Fed and rates` | the lane; must match the story list (`consensus_timeline.THEME_ORDER` has the lanes) |
| `mood` | `fear` | the colour: `greed` (a reason to buy), `fear` (a reason to sell or hide), `mixed` (argued both ways) |
| `voices`, `of` | `12`, `40` | how many of the voices read that week told the story; the bar's shading |
| `line` | one sentence | the table under the chart |

**The rule** (`MIN_WEEKS`, `WINDOW`, `MAX_GAP` in the module): a story is drawn once it
has been told in 3 of 4 consecutive weeks. One quiet week inside a run is bridged; two
end it, and a later return is a second bar on the same row. A story told two weeks
running at the newest week is dashed, "on watch". Everything else is a grey dot in the
"Did not stick" row. The "In the running" table lists what the last four weeks hold that
is not a bar yet.

The axis is the calendar year in Sunday slots, so a week the job missed is simply an
absent week. Until three weeks are on file there are no bars, and the page says when the
first can appear.

## The outlook page: where the professionals see the year ending

`outlook-YYYY.html` tracks year-ahead forecasts: the dollar, S&P 500, 2027 earnings, fed
funds, the 10-year yield, gold and Brent. Banks, strategists, surveys, newsletters and
official forecasts only: no retail and no YouTube (Matt, Dec 21, 2026), with two exceptions he
asked for: the RiskReversal desk (Danny Moses, Vincent Daniel and Porter Collins, Dec 24) and
Lyn Alden's interviews (Dec 26). Every weekly page links to the newest one. `src/consensus_outlook.py` renders it from `consensus/outlook/YYYY.json`.

```mermaid
flowchart LR
  A[Bank and strategist forecasts] --> L
  B[Reuters polls, BofA and Spectra surveys] --> L
  C[Fed projections, EIA, FactSet] --> L
  L[(consensus/outlook/2027.json<br/>one dated row per call, never overwritten)] --> M[Median and range<br/>newest call per team]
  L --> V[What moved<br/>newest call vs the one before]
  M --> P[outlook-2027.html]
  V --> P
```

**The file is a ledger.** When a forecaster changes a number, add a row; never edit or
delete the old one. The median, the range, the split against today's level and the "What
moved" table are all computed from the rows.

| Key | Shape | Notes |
|---|---|---|
| `updated`, `summary` | date, text | the bottom line is written by hand each week |
| `metrics` | `{id, name, axis, now, now_date, fmt, flat, shift, up, down}` | `now` is the last close. Within `flat` of it a call reads "about flat"; a change of `shift` or more is a move |
| `calls` | `{metric, source, date, value, url}` plus optional `low`/`high`, `basis`, `was`, `listed`, `confirmed`, `note` | `date` is the forecast's own date (or `YYYY-MM`); `listed: true` when only the day it was seen listed is known. `was` is for an earlier number known only from the report of the change |
| `reads` | `{topic, source, date, lean, view, url}` | views without a year-end number; a changed `lean` is a move |
| `kinds` | `{source: poll, survey, official or newsletter}` | anything not named is a `house` |
| `signals` | `{title, intro, rows: [{sign, now, status}]}` | signs the dollar is turning; status `yes`, `watch` or `no`. A row can carry `cot: {date, net, low, high, pct}`: speculators' net position in dollar index futures, its three-year range, and the share of those weekly reports with a lower net. `consensus_gather.py` writes it to `outlook.md` from the CFTC's public data |
| `outliers` | `{source, date, view, links}` | BCA Research: shown for contrast, never counted |

**What counts toward the median**: houses only, on a `year-end`, `12-month`, `Q4 average`,
`H2 average` or `full-year` (earnings) call. Polls, surveys and official forecasts are
drawn as diamonds beside them. A `full-year average` is shown and not counted. A call not
published or confirmed in 75 days is drawn hollow and drops out, so set `confirmed` to the
day a list still shows an unchanged number.

**Layout** (Matt, Dec 24, 2026): "At a glance" draws each asset's range on its own scale,
with the median, today's level and, from five counted houses up, the middle half. Below it
the dot cards sit two to a row; the dollar card keeps the full width for its signs table,
and any card takes the full width while its list of calls is open. Phones get one column.

## Previewing a week by hand

    PYTHONPATH=src .venv/bin/python scripts/export_consensus_page.py /tmp/consensus
    open /tmp/consensus/index.html

## The first week

`consensus/2026-12-16.json` was converted from the Dec 16 snapshot document (the
format chosen for the page), with its stance rows from the same week's scoring.
