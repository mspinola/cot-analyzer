---
name: consensus-weekly
description: Build this week's consensus snapshot (consensus/<week>.json) from the ~48 voices in config/consensus_sources.toml and open a pull request with it. Run on Matt's Mac, Sundays at 2 PM ET (after the 7 AM ET retail summary); the weekly scheduled task calls this.
---

# Weekly consensus snapshot

Goal: one file, `consensus/<week>.json`, that answers "what do the average investor and
the financial media think this week, and what is driving that story?", in the same
scannable format as the weeks before it, and a pull request that adds it. Matt merges;
the VPS cron publishes merged weeks to consensus.bluemagicai.com within the hour
(docs/consensus-publishing.md has the schema and the publishing flow).

## Rules that never bend

- **Open a pull request; never merge it, never push to main**, never change anything on
  the VPS (the only VPS access is the gatherer's fallback read of the retail summary).
- **The repo and the site are public.** Paid sources (42 Macro, Howell's Global Liquidity
  Watch, anything behind a login) are paraphrased in a line or two, never quoted at
  length, never attached. Licensed survey data (AAII, NAAIM from the marketdata store):
  headline numbers only. No claude.ai links. No HTML in any text.
- **Who counts** (Matt's calls): 42 Macro is part of the consensus (Newsletters). There is
  no non-consensus benchmark: CMR and Gold Investor Research are out entirely; don't name
  CMR. Dan Nathan, Anthony Pompliano and Gareth Soloway are sources like any other:
  scored at their own stated view, with no "(fade)" tag or marker anywhere on the page.
  The only difference is that the fades card calls them out ("the contrarians' favorite
  fades": the whole consensus is the fade; these are the purest read of it).
- One file per week, named for the **Sunday** the week ends on (Monday to Sunday; Matt
  moved it from Wednesday on 2026-12-16, so weeks before Dec 20 end on a Wednesday). A
  catch-up run on a later day still files under the Sunday just gone.

## 0. Should this run at all?

`PY` below is the repo's venv Python. A worktree has no `.venv` of its own, so use the main
checkout's: `PY="$(git rev-parse --path-format=absolute --git-common-dir)/../.venv/bin/python"`.

1. `WEEK` = today if today is Sunday, else the most recent Sunday
   (`scripts/consensus_gather.py` prints the one it uses).
2. `git fetch origin`. Stop and report (no new work) if `consensus/$WEEK.json` is already on
   `origin/main`, or a branch `consensus/week-$WEEK` already exists on origin (an earlier
   run opened its PR; say so and link it).
3. If today is past the following Saturday (more than six days late), stop and report:
   the week has passed and a snapshot built now would describe the wrong week.
4. **Redo** (only when Matt asks to rebuild a week that is already on main): skip 1 and 2,
   use the branch `consensus/week-$WEEK-redo`, replace the file, and say in the PR that it
   replaces the published week.

## 1. Branch

Work on a fresh branch from `origin/main`: `git switch -c consensus/week-$WEEK origin/main`
(in the task's worktree if it has one; never on top of Matt's uncommitted work: if the
checkout is dirty and not a worktree, use `git worktree add`).

## 2. Gather (mechanical)

```bash
CONSENSUS_VPS=root@bluemagicai.com $PY scripts/consensus_gather.py --week $WEEK
```

If Wednesday's midweek check ran, `INDEX.md` names its gather folder near the top: read
its mainstream and busy-YouTube files too, because those feeds only keep a few days and
the early-week headlines are gone from Sunday's fetch.

It writes to `~/.cache/consensus-weekly/$WEEK/` (outside the repo): `INDEX.md` (a checklist
of every voice with what was fetched and what is left to do), `voices/<slug>.md` (each
voice's items from the week: RSS posts, YouTube titles and descriptions, paths of new paid
files), `surveys.md` (AAII, NAAIM, Meisler's Saturday poll), `prices.md` (the week's closes from the marketdata
store), `retail_social.json` (the collector's pre-scored Reddit and StockTwits rows) and
`manifest.json`. The retail summary comes from the marketdata store
(`social/retail_social/weekly/<week>.json`, written on the Windows producer at 7 AM and
synced to the Mac); `CONSENSUS_VPS` (`root@bluemagicai.com`) is only a fallback while the
old VPS collector still runs. A feed that
fails is a coverage note, not a reason to stop. YouTube feeds hold only the newest 15
uploads, so a busy channel (Bloomberg, Meet Kevin, Jikh) gets a to-do to browse its Videos
tab for the start of the week.

## 3. Read (judgement)

Work down `INDEX.md`, camp by camp. Budget up to 90 minutes; the first full run took about 15. Breadth beats depth.

- **Feed items**: read the titles and excerpts; open the two or three posts per voice that
  carry a market call.
- **Local files** (paths listed): read them with the Read tool (PDFs work). 42 Macro: the
  latest Around the Horn is the main read (regime, KISS model positioning, what they
  like and dislike). The slide deck (`decks/ath`) arrives by Saturday and the transcript
  (`transcripts/ath`) of the same show only on Monday, so on a Sunday the newest show is
  the deck and any transcript listed is last week's show: score from the newest show,
  and use the older transcript only for context. A deck is the slides, not the spoken
  commentary, so take positions and regime calls from it and do not invent the talk. Howell: the Global Liquidity Watch's liquidity call.
- **Browser to-dos** (Claude in Chrome; Matt is signed in to audioscrape and X):
  - *CNBC Fast Money first* (Matt's priority): audioscrape.com/podcast/cnbcs-fast-money,
    every episode in the week; click into each, get_page_text; final trades are at the
    end (pages over 50 KB get cut, so scroll to the end if needed). Cross-check episode
    titles with the simplecast feed in the voice file.
  - *Quiver CNBC tracker* (quiverquant.com/cnbctracker/): the "Recent Recommendations -
    All Personalities" table covers Fast Money, Halftime and Mad Money picks with a
    direction. Keep the last 7 days. It feeds the TV camp's rows (Halftime and Mad Money
    voices especially) and a Details table of CNBC picks by asset.
  - *Dan Nathan*: cnbc.com/dan-nathan, click "read more", the "Disclosures as of" line is
    his actual positions; plus his Quiver page. **Score his positions over his talk.**
  - *X* (Pompliano, Kobeissi, Darius Dale, Lead-Lag): get_page_text returns only the
    first post, so use read_page (the accessibility tree) after scrolling; keep the week's
    posts.
  - Quiver: ignore rows dated in the future, and read a plain "Final Trade" in context
    (some are sells); cnbcfix.com has Halftime final trades too.
  - JavaScript `fetch` output gets blocked by the extension; read rendered page text.
- **Bloomberg podcasts.** Bloomberg and Wall Street Week are scored from their podcast
  transcripts, not headlines. The gatherer saves each episode's transcript under
  `voices/bloomberg/` and `voices/wall-street-week-bloomberg/`, and the voice file lists
  them ("TRANSCRIPT (read it)"). There are about 20 Bloomberg episodes a week, so read in
  this order: the titled Surveillance episodes (the radio show, several strategist
  segments each), Daybreak, then the "Surveillance TV" episodes for the guests you have
  not already heard; Bloomberg Intelligence for sector and company calls (AI / semis,
  energy, banks); Odd Lots only when it is about markets. Tally what guests and hosts
  say per asset (stocks, AI / semis, oil, rates short end and long end, dollar, gold) day
  by day, then score the week weighted to the last three shows. When the tone turned
  during the week, say so in the mainstream camp bullet in one line ("turned from very
  bearish to slightly bearish by Friday; AI demand seen as intact"). A row scored this way
  does not carry `"basis": "headlines"`. Paraphrase only: no quotes from the shows, and
  the transcripts stay in the cache folder, never in the repository.
- **Guest spots** (Alden, Gromen, Howell, Soloway): the gatherer watches about 30
  interview shows (`[guests] hosts` in the source list) and lists any upload whose title
  names one of them under that voice as "[guest on <show>] <title>". Score it for the
  guest, under the guest's name, not for the show. INDEX.md says how many host uploads
  were checked and which hosts failed or were cut short. Still do the one web search
  each as a backstop, and skip clip channels that re-post old interviews.
- **The Idea Farm digest** (Matt, Dec 20): Meb Faber's weekly email of Wall Street and
  asset-manager research, sent Sunday morning from mebane@theideafarm.com. Read it with
  the Gmail connector (search `from:theideafarm.com newer_than:8d`, then get the thread
  as plain text; read only, never label, archive or reply). It is a digest of other
  houses' research, not one voice, so it is **never a stance row**: it feeds a
  "Wall Street research" tile beside the headline and one Details table (section 5).
  **Read the papers, not the blurbs** (Matt, Dec 20: quality of the read comes first,
  run time is not a constraint; a tile built on the email's one-line summaries is not
  worth keeping). Open every Research and Bonus Content piece that carries a market
  view and read it: short notes in full; for a long outlook, the executive summary, the
  forecast tables (index target and EPS, 10-year, fed funds, dollar, oil, gold), the
  allocation section and the risks. Note per house what it says on each scored asset,
  with its numbers, its horizon (this week, next year, evergreen) and whether it was
  written before or after the week's main move. Skip the sponsor block, podcasts
  recorded before the week and pieces that are not about markets (name the skipped
  ones in the table's note). A paper that will not load is listed as not read, never
  filled in from the blurb. No email this week (or Gmail not connected): say so in the
  coverage note and leave the tile out.
- **Mail to-dos** (`mail: <search>` in a voice's file; Matt, Dec 20): letters that only
  arrive by email. Run the search with the Gmail connector and read the newest thread as
  plain text (read only: never label, archive or reply). The one so far is **George
  Tkaczuk's Weekend Report** (free; a growth-stock, IBD-style read of market condition).
  The email is a short note with a "click here to read letter" link to the PDF: fetch
  that PDF and read the opening "Market Condition" section and the index notes; the
  appendices repeat every week and are skipped. Score **US equities** (rally attempt and
  adding exposure is +1, confirmed uptrend and fully invested +2, cash or correction −1
  or −2) and **AI / semis** only when he speaks to that group's leadership. Do not
  list his stock picks. **Timing**: the letter lands Sunday late morning or early
  afternoon, which is why this job runs at 2 PM (Matt, Dec 20). Score this Sunday's
  issue. If it has not arrived yet, score the newest one on hand and say its date in
  the coverage note ("George Tkaczuk: Dec 13 issue"). Nothing in nine days, or Gmail not
  connected: he goes to "Not covered". Wednesday's midweek check reads the fresh issue when Sunday's run missed it.
- **Search to-dos**: one web search each (Barron's weekly summary via intellicurious.com;
  Reuters Wall St Week Ahead).
- cnbc.com article pages, bloomberg.com, barrons.com and marketwatch.com do not load
  from scripts; headlines and secondary write-ups are fine.
- **YouTube captions.** The gatherer reads the captions of each YouTube voice's newest
  long videos (up to three, its guest interviews included) and saves them beside the
  voice file like podcast transcripts ("TRANSCRIPT (read it)"). Read those before
  scoring: a row scored from a transcript does not carry `"basis": "headlines"`. Captions
  are auto-generated, so names and tickers are often misspelled and there are no speaker
  labels; in a guest interview, score what the guest says, not the host. YouTube refuses
  a machine that asks too fast or too often, so the gatherer paces itself (45 requests a
  run, four seconds apart, each video asked for once ever) and stops asking at the first
  refusal. INDEX.md gives the counts; "left unread" videos fall back to title and
  description, and a STOPPED line goes in the coverage note. Never work around a refusal
  by fetching captions another way in the same run: it lengthens the block.
- **Podcast audio.** CNBC Halftime, Mad Money, Squawk Pod, Barron's Live and Streetwise,
  WSJ Take On the Week, FT Unhedged, Schwab On Investing, Motley Fool, Reuters Morning Bid
  and Eisman publish no transcripts, so the gatherer transcribes their newest episodes on this Mac
  (mlx-whisper; about a minute per quarter hour of audio, so a full week adds up to 50
  minutes to the gather; episodes done on Wednesday are not redone). The files sit beside
  the voice file like the others. They spell names by ear (Cramer comes out as "Kramer"), open with advertisements and carry no speaker
  labels: skip the ad reads, and tell panelists apart by how the host addresses them.
  **A transcript is a full read only for the assets the show discussed.** Score those from
  it, with no `basis`; an asset that rests only on the outlet's headlines keeps
  `"basis": "headlines"` even when another row of the same outlet does not. A guest's view
  is not the outlet's: weigh the hosts and the week's several guests, and where one guest is
  the whole show say so in the voices table. Motley Fool's weekend episodes and any
  personal-finance or company-profile episode are not market reads.
  For Halftime and Mad Money, picks named on air count like Quiver's tracked picks.
- **Where the transcripts come from.** The Windows producer makes both kinds daily
  (`scripts/consensus_media.py`) into the store's `social/consensus_media/`, and the
  gatherer reads that copy first; "already done" in INDEX.md counts those. Whatever is
  missing the gatherer makes itself on the Mac, within the limits above. If INDEX.md shows
  many episodes transcribed here on a Sunday, the producer's task has stopped: say so in
  the PR.
- **Missing packages.** If INDEX.md says a package is not installed, install it once
  into the main checkout's venv with uv (the venv has no pip):
  `uv pip install --python "$PY" youtube-transcript-api mlx-whisper`, then rerun the
  gather. ffmpeg comes from Homebrew.
- **Check recording dates.** Real Vision re-uploads old shows with new dates, and guest-
  spot searches return reposts: score a view only if it was recorded this week.
- YouTube's Videos tab lists about 30 uploads; for a channel that posts more, sample the
  start of the week through search ("<channel> <date>").

Keep a note per voice: date read, one-line evidence, and the calls. That becomes the
voices table in Details and the coverage table.

## 4. Score

One `stances` row per source per asset it **addressed this week**:
`{"source", "group", "asset", "stance"}`. `source` is the exact `name` in
`config/consensus_sources.toml`; `group` its camp. No `fade` key.

Add `"basis": "headlines"` to every row of a source you scored from headlines, video or
clip titles, or subtitles alone (no article body, transcript or video watched). The row
counts the same; the page draws it hollow with a "headlines" tag, so a 0 that only means
"the headlines were mixed" is not read as a considered neutral (Matt's call, Dec 16).
Leave `basis` out for a full read.

| Score | Means | Typical wording |
|---|---|---|
| +2 | clear bullish call or position, with conviction | "buy", "long", "load up", target well above spot, owns it |
| +1 | leans bullish | "buy the dip", "constructive", "overweight", bullish with caveats |
| 0 | genuinely balanced or "wait and see" on an asset they discussed | "range-bound", "neutral" |
| −1 | leans bearish | "cautious", "trim", "hedge", "underweight", "rally to sell" |
| −2 | clear bearish call or position | "sell", "short", "crash", "bubble", owns puts |

- Silence is not 0: no row for an asset the voice did not discuss. A news headline with
  no opinion is silence too; 0 is for a voice that weighed the asset and came out balanced.
- A disclosed position sets the score: owning puts or a short is −2, owning calls or the
  asset outright is +2, whatever the tone of the talk.
- A panel show (Fast Money, Halftime) is scored on what most of the panel said. One
  panelist's view is not the show's: no row.
- **Nobody is counted twice.** Dan Nathan is scored once, under RiskReversal; the Fast
  Money row reflects the other panelists.
- Positions beat words (Nathan's disclosures, final trades, 42 Macro's KISS weights).
- Fed policy is not an asset row; it goes in drivers and the scoreboard's Fed line.
- Assets, spelled exactly, so weeks compare: `US equities`, `AI / semis`, `Defensives`,
  `Treasuries`, `US dollar`, `Gold`, `Oil`, `Bitcoin`, `HY credit`, `Cybersecurity`. Add a
  new one only when three or more voices talk about it.
- **One name per thing, everywhere in the file.** Use the asset names above in every
  table, label and bullet too: `US equities`, never "US stocks"; `AI / semis`, never "AI
  and semis"; `Oil`, never "Oil / energy" (the checker warns). An asset with no majority
  is "Split" (with its lean), not "Mixed" or "Low"; "Thin" is only for fewer than five
  sources; a source's own two-sided view is "mixed", scored 0.
- **Short cells.** In the `drivers` and `herd_trader` tables keep every cell to about a
  dozen words (90 characters; the checker warns). These are the landing tables and are
  read at a glance: one fact or one reason per cell, the rest goes in Details.
- Retail social: start from `retail_social.json`'s `stances`, then sanity-check each row
  against the raw counts shown beside it. Drop a StockTwits row built on fewer than three
  days of collection (the summary's `coverage` says how many) and say so in the coverage
  note. A ±2 needs a lopsided tag split, not a near-even one (46% bullish is at most −1).
  Reddit gives a lean only for US equities and AI / semis; otherwise it is the bullets
  and Details tables.
- Calibrate against last week's file (`previous_week` in the manifest): the same words
  should get the same score. A source that moved two points needs a reason you could
  defend in one line.
- Mainstream is usually thin, and Matt has **no** Barron's, WSJ or Bloomberg
  subscription: use only the free proxies in the source list (headline RSS, YouTube clips,
  podcast transcripts, intellicurious.com's Barron's summary). Score each
  outlet from its transcripts first and its headlines (share bullish vs bearish) where it has none, so the camp has at least five
  rows. An outlet with nothing reachable goes to "Not covered"; three weeks running,
  propose dropping it in the PR.

## 5. Write the file

Copy the shape of the most recent week in `consensus/` (same sections, same order, same
tone; docs/consensus-publishing.md has the schema). Scannable: tables and bullets, short
sentences, emoji markers 🟢 🔴 🟡 ⚖️ on calls, no paragraphs longer than four sentences.

- `period` (Monday to Sunday, "Dec 14–20, 2026"; the gatherer also pulls the Sunday
  before as a grace day: use those items only if last week's file missed them; the first
  Sunday week, Dec 20, overlaps the Dec 16 Wednesday week, so say what is new since it), `built_from` ("48-voice source list"), `week`, `schema: 1`.
- `bottom_line`: one paragraph opening "The crowd is …", the split and the one thing
  everyone agrees on.
- `drivers`: a ranked table (#, Driver, What happened, Who it moves, How the crowd is
  reacting); its `intro` says what changed since last week.
- `stories`: the week's narratives for the year page (timeline.html), which draws a story
  once it has been told in 3 of 4 consecutive weeks. Up to ten, the `drivers` first, each
  `{id, title, emoji, theme, mood, voices, of, line}`:
  - **`id` is what joins the weeks, so reuse before you coin.** Read
    `config/consensus_stories.toml` and last week's `stories` first. Same story in new
    words: same `id`, this week's `title`. A story that turned around (hawkish Fed to
    "the Fed is done") is a new id. A genuinely new story: add it to the TOML (id, title,
    theme, about) in this PR.
  - `voices` / `of`: count as you read. Tick each story a voice told in your per-voice
    notes; `of` is the voices read this week (Read or Partial in the coverage table),
    `voices` how many of them told it. Leave out anything under three voices.
  - `mood`: `greed` (told as a reason to buy), `fear` (a reason to sell or hide), `mixed`
    (argued both ways). `theme` must be the story list's. `line`: one sentence, how the
    crowd tells it this week.
  - Stories that were here last week and are gone need no entry: absence is the data.
- `beside`: the reads that are NOT in the score, shown beside the headline (Matt's call,
  Dec 16: beside it, never inside it). `{intro, tiles: [{name, read, note}], note}`. The
  page adds the first tile itself (media and commentary on US equities, from the stance
  rows). Write two more: **investor surveys** (AAII, NAAIM and Helene Meisler's Saturday
  poll in ONE tile, in words only: where individual investors sit against their long-run
  average, whether managers are lightly or fully invested, and which way the traders who
  answer Meisler's "next 100 S&P points" poll lean and whether the spread is past her
  +/-30 "wide" mark (she reads a wide one against the crowd; `surveys.md` has the newest
  polls and says STALE when this Saturday's has not been typed in yet), with `"link": {"label": "Current readings and history on the
  Sentiment Surveys monitor", "url": "https://sentiment.bluemagicai.com/"}`; Matt, Dec 17:
  the numbers already live on the surveys page, so no AAII, NAAIM or Meisler figures in
  the tile and no rows for them in `numbers`; Meisler's poll joined Dec 21) and **Wall Street targets** (the average
  strategist S&P target against the index, from a free write-up). `read` starts with Bullish, Bearish or Neutral where it can, so it
  is coloured. The `note` under the tiles says what the gap between them means. These are
  never stance rows.
  - **Wall Street research (The Idea Farm digest)** gets a tile each week it arrives:
    name "Wall Street research (The Idea Farm digest, <Mon D>)", `read` the overall lean
    in a few words (start with Bullish, Bearish or Neutral), `note` what the houses argue
    per asset with their numbers, whether the pieces are about the week or the year
    ahead and whether they predate the week's move, and a `link` to the public post
    (`https://news.theideafarm.com/p/<mm-dd>`, given at the foot of the email). Add one
    Details table: House, Piece, What it argues, Calls and numbers, Horizon. Use the same
    read in "Newsletters vs Wall Street" so that table is not only target numbers.
    Paraphrase; no charts and no long quotes.
  - **Occasional surveys** get a tile of their own in the week they are published (Matt,
    Dec 17). The one to expect is Brent Donnelly's am/FX reader survey (Spectra Markets,
    run on X and in his newsletter, a few hundred macro traders): the gatherer lists new
    `AMFX*.pdf` files under the Spectra voice. Tile name: who was asked, by whom and when.
    `read`: the two or three strongest majorities in plain words. `note`: the number of
    respondents, each headline share, the horizon (his year-ahead survey is a view on
    next year, not on this week) and what it did not ask. Add one Details table with the
    top answer per question. Headline shares only: it is a paid, confidential letter, so
    no charts, no long quotes and none of his trade ideas. A survey is never a stance
    row; Donnelly's own view, from the same letters, is scored like any newsletter.
- `ags`: corn, soybeans and wheat, **beside the score and never in it** (Matt, Dec 22): no
  stance rows, no story, no mention in the bottom line unless the crowd itself is talking
  about grains. Start from `ags.md` in the gather folder.
  - `funds` per crop, `funds_date` and `funds_prev`: copied from `ags.md` as they are. The
    page writes the words and draws the 3-year range from the numbers.
  - `usda`: two short sentences per crop from the newest WASDE: US ending stocks, this
    month against last and against the trade's average estimate, and the farm price. The
    report is monthly: between reports keep last week's cells and `usda.date`. When
    `usda.next` has passed, read the new one and set the next date.
  - `analysts` per crop: a list of `{name, show, lean, view}` from the `[[ags]]` sources in
    config/consensus_sources.toml (`ags.md` lists them and the transcripts it read). One
    entry per person who gave a view on that crop **this week**, one or two short sentences,
    paraphrased. `lean` is `bullish`, `neutral` (mixed, or "wait") or `bearish` on the price
    over the coming weeks, by what they said, not by what the chart did. On a guest show
    the `name` is the guest and `show` the program; a guest who is already on the list is
    one view, not two. An export-sale or yield post is news, not a view. Leave out anyone
    with no view that week; never carry an old one forward. The page counts the leans.
  - `price`: Friday's close and the week's change, from the ZC, ZS and ZW rows of
    `prices.md` (cents: 441.25 is $4.41), naming the contract month; if the row says "rolled", give the close without a change.
  - `bullets`: two or three. Where do USDA, the funds and the analysts disagree, which side is
    crowded, and what is the next date that could change it.
- `herd_trader`: "If the herd were one trader": position table, biggest risk, what flips it.
  The **Conviction** column is the herd's, and it is computed: from the asset's stance
  rows, High when 70% or more of its sources are on one side, Medium from 55%, Low below
  that, Thin under five sources (the Agreement table's cut-offs). Name the asset in the
  Position cell exactly as the scores do ("Long Gold", "Underweight US equities") so the
  page can match it; the page overwrites the cell and the checker warns when the written
  word differs. Size is still your judgement.
- `stances`, then `agreement_note` when one camp dominates the row count.
- `scoreboard`: one row per **every** scored asset with `row_assets` and `camp_groups`
  filled in. `Agreement` is High at 70% or more on one side, Medium from 55%, Low under
  it (then the call is "Split"); with fewer than five sources write "Thin (N sources)". **Each
  camp cell's words must match that camp's average score** (the page prints the average
  under the words; the checker fails a contradiction). Write each camp cell as marker and
  call ("🔴 Bearish", "🟡 Neutral", "Split", "No read"); a single-voice cell names the
  voice in brackets ("🔴 Bearish (Nathan only)"). The page draws the dots itself.
- `camps`: one box per camp; Fast Money gets a trader table; the retail box uses the
  summary's bullets and links sentiment.bluemagicai.com.
- `fades`: intro, table (source, their lean this week, fade says), bullets; say which fade
  is new information and which just agrees with the herd.
- `source_links`: `{source: url}` for every scored source, copied from each voice's `url`
  in the source list; the page links the "Every score, by source" table with it.
- `numbers`: **closes come from a price feed, never from a web search** (Matt, Dec 20:
  the first Sunday file printed Thursday's Nvidia price for a week that ended Friday).
  Start from `prices.md` in the gather folder (the marketdata store on disk: VIX, WTI,
  gold, the index futures and ETFs, with the week's change and its low and high close).
  For what the store does not hold (NVDA and other single stocks, the cash S&P 500 and
  Nasdaq Composite, the 10-year yield, the spot dollar index, spot bitcoin) read daily
  bars from the TradingView connector (`get-ohlcv`, e.g. `NASDAQ:NVDA`, `TVC:DXY`).
  Every row is the week's last close, with its date; a futures row says "front future".
  A level quoted by a voice or a write-up is a cross-check, not the source. If neither
  feed has a row, leave it out and say so in the coverage note rather than print an
  intraday or day-old figure.
- `catalysts` (dated
  events AFTER the week's end only), `details` (voices table, Fast Money
  final trades, CNBC picks from Quiver, callout calls, 42 Macro vs the herd, surveys, the
  retail summary's tables, and "What moved since last week": sources and camp averages
  that changed by a point or more), `coverage` (read / stale / not covered per camp, and a
  note with "N of 48 voices"), `sources` (public URLs only).

## 5b. Update the outlook

`consensus/outlook/<year>.json` is the running year-ahead page (docs/consensus-publishing.md,
"The outlook page"). It is **a ledger: add rows, never edit or delete an old call**. The page
works out the medians and what moved. No retail and no YouTube on it,
with two exceptions Matt asked for: the RiskReversal desk (Dec 24) and Lyn Alden (Dec 26), in the table below. If this step runs
into trouble, leave the file as it was, say so in the PR, and carry on with the week.

1. Set `updated` to today and each metric's `now` / `now_date` to the last close, from the
   same feeds as `numbers` (TradingView: `FX:EURUSD`, `SP:SPX`, `TVC:US10Y`, `COMEX:GC1!`,
   `TVC:UKOIL`; fed funds is the middle of the target range).
2. Look for changed forecasts since the last `updated`:

   | What | Where | How often |
   |---|---|---|
   | S&P targets and EPS | search "S&P 500 <year> target cut OR raised"; the lists already linked in the file | weekly |
   | Dollar | MUFG monthly FX outlook, ING FX forecasts, Reuters FX poll (first days of the month), bank EUR/USD lists | weekly look, mostly monthly |
   | 10-year and Fed | search "Reuters poll Treasury yields", "brokerages Fed forecast factbox", bank yield forecasts | weekly look |
   | Fed projections | the Fed's March, June, September and December meetings | quarterly |
   | Earnings | FactSet Earnings Insight PDF (<year> growth in the text; the dollar EPS is only in a chart image) | most Fridays |
   | Oil | EIA Short-Term Energy Outlook, bank Brent forecasts | monthly |
   | Gold | bank year-end targets | weekly look |
   | Surveys | the BofA fund manager survey (macenews.com), Spectra's reader survey when one runs, the Philadelphia Fed's survey of forecasters | monthly / occasional / quarterly |
   | Newsletters, KKR and other research | the week's voices and the Idea Farm digest, only where they give a view on the whole year | weekly |
   | RiskReversal guests Danny Moses, Vincent Daniel and Porter Collins | the week's RiskReversal transcripts, already read for the snapshot | when they give a view on the whole year: a `reads` row under "Moses, Daniel and Collins (RiskReversal)", or a `calls` row (kind `newsletter`) if one names a year-end number. Their yearly "Padillas" are deliberate long shots, not views: leave them out (Matt, Dec 24). Dan Nathan's own positions stay in the weekly snapshot |
   | Lyn Alden | her interviews and newsletter, where the week's read already found them | when she gives a view on the whole year: `reads` rows under "Lyn Alden", linked to the show's own upload. Clip channels re-upload her interviews: never count a copy |
   | BCA Research | public headlines only; `outliers`, never a call | when seen |

3. A changed number is a new `calls` row with the forecast's own date and a link to where it
   was read. An unchanged number still on a current list: set `confirmed` to today on its
   newest row (the one edit allowed). A changed view: a new `reads` row with a new `lean`.
   A write-up repeating an old forecast is not a new call: check its date first.
4. Update the `signals` rows. On the crowded long-dollar row, copy the `cot` block from
   `outlook.md` in the gather folder as it is. Its status is `yes` when the BofA survey names
   long dollar the most crowded trade and `cot.pct` is 90 or more, `watch` when only one of
   the two holds, `no` when neither does. Then rewrite `summary` (three or four sentences)
   only when the picture changed. Read it against the computed table before committing.
5. `scripts/consensus_check.py consensus/outlook/<year>.json`. List every move in the PR,
   dollar first (it is Matt's main concern).

## 6. Check

```bash
PYTHONPATH=src $PY scripts/consensus_check.py consensus/$WEEK.json
PYTHONPATH=src $PY -m pytest -q tests/test_consensus_page.py tests/test_consensus_check.py
PYTHONPATH=src $PY scripts/export_consensus_page.py /tmp/consensus-preview
```

Fix every error. Fix warnings where they point at a real slip; list the rest in the PR.

## 7. Pull request

Commit only `consensus/$WEEK.json`, `consensus/outlook/<year>.json` (and `config/consensus_stories.toml` when the week
adds a story; name the new ids in the PR) ("Consensus: week ending <Mon D>"), push
`consensus/week-$WEEK`, and open a PR to main (GitHub MCP `create_pull_request`, or `gh`).
Body: the bottom line, the scoreboard's consensus calls in a short list, coverage
(N of 44), the outlook calls that moved, what could not be read and why, the checker's remaining warnings, and
"Merging publishes it to consensus.bluemagicai.com within the hour." Assign mspinola.
Do not merge.

## 8. Report

End the run with: the PR link, the bottom line in one sentence, coverage, and anything
Matt has to fix (an expired sign-in, a dead feed, a missing paid file).
