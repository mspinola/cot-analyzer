# Publishing sentiment.bluemagicai.com

The app's `/sentiment` page is local-only (`src/local_pages.py`). Its public copy is one
static HTML file at https://sentiment.bluemagicai.com, rendered by
`src/components/sentiment_static.py` and pushed to the public repo
[mspinola/surveys-dashboard](https://github.com/mspinola/surveys-dashboard) by
dbmf-tracker's `deploy/publish_pages.py --key surveys`, the same publisher as the DBMF,
AHLT and ORR monitors. Publishing NAAIM's and AAII's history was cleared against their
terms on 2026-11-09.

## Where it runs, and why there

On the VPS, from root's crontab (`server-side/publish-surveys.cron`), daily at 19:15 New
York time: `scripts/publish_surveys.sh` renders the page and calls the publisher, which
pushes only when the page changed.

The VPS already holds everything the page needs: this repo with its venv, `cotmetrics`
and `cotmetrics-config` (the real `params.yaml`), and both stores, which the Windows
producer pushes after each of its runs. The Windows box was considered first and dropped:
it has the stores but not the code that draws this page (the DBMF, AHLT and ORR pages
are drawn by dbmf-tracker itself), so it would have needed three more clones, a venv, and
a `git pull` after every change. On the VPS, code changes reach the page with the app's
ordinary deploy.

**One machine is scheduled.** Each publish force-pushes a one-commit branch. The Mac's
copy of the script stays for a hand publish or a test (`--dry-run`), and must not be
scheduled. The first publish was made from the Mac on 2026-11-09.

## What the job reads

From the server's `.env` it takes only `COTDATA_STORE`, `MARKETDATA_STORE`,
`COTMETRICS_PARAMS` and `COT_VIZ_CONFIG`, by parsing rather than sourcing (the file also
holds mail and admin credentials). It refuses to run without a real `params.yaml`,
because cotmetrics would otherwise read a 6-symbol sample in silence. It keeps its own
cotmetrics cache under `/root/trading_workspace/.local-state/cot-analyzer`, apart from
the app's `data_cache`, so the two processes never write one cache at once.

## One-time setup on the VPS

    cd /root/trading_workspace
    git -C cot-analyzer pull --ff-only          # the renderer (#169) and this script
    git -C marketdata pull --ff-only            # registry entries for AAII and NAAIM (#41-#43)
    systemctl restart cot-analyzer               # the app picks up the beacon allowlist
    git clone git@github.com:mspinola/dbmf-tracker.git     # the publisher, read only
    cd /root && git clone git@github.com:mspinola/surveys-dashboard.git
    /root/trading_workspace/cot-analyzer/scripts/publish_surveys.sh --dry-run
    crontab -l 2>/dev/null | cat - /root/trading_workspace/cot-analyzer/server-side/publish-surveys.cron | crontab -

Pushes use root's existing GitHub key (the one its other clones use). Then run
`server-side/verify-deploy.sh` for the app restart, as after any deploy.

## Keeping it current, and when it fails

- BofA's fund manager survey: collected, not typed. The Windows producer's task `bofa fms`
  (Tuesdays and Wednesdays 18:00, `server-side/windows/bofa-fms.cmd`, with
  `register-bofa-fms.cmd` to set it up) runs `scripts/collect_bofa_fms.py`, which reads
  MaceNews's write-up of each survey through the site's WordPress API (cash, net equity
  allocation, growth and inflation expectations, most crowded trade, top tail risk) into the
  store at `social/bofa_fms/fms.csv`, then sync-store and push-to-server; the 19:15 publish
  picks it up. The survey is published on a Tuesday near the middle of the month. The first
  run seeds the store file from `src/components/bofa_fms.csv`, every survey since December
  2019 as read on 2026-12-21. If an article cannot be read (no cash or equities found) the
  script writes nothing and exits 1 (the log is `_raw\bofa_fms\bofa_fms.log` in the store);
  a number it reads wrong is fixed in the script's `CORRECTIONS` (an edit to the store file
  alone is read over while the article is under 70 days old). The operator cleared publishing these headline numbers on 2026-12-16.
- Schwab's Trading Activity Index: collected, not typed. The Windows producer's task
  `schwab stax` (Mondays and Tuesdays 18:00, `server-side/windows/schwab-stax.cmd`, with
  `register-schwab-stax.cmd` to set it up) runs `scripts/collect_schwab_stax.py`, which
  reads the release from the JSON feed behind Schwab's press room (score, five names
  bought, five net sold) into the store at `social/schwab_stax/stax.csv`, then sync-store
  and push-to-server; the 19:15 publish picks it up. The release comes on a Monday early
  in the next month. The first run seeds the store file from
  `src/components/schwab_stax.csv`, every release since January 2024 as read on
  2026-12-21. If the feed changes shape the script writes nothing and exits 1 (the log is
  `_raw\schwab_stax\schwab_stax.log` in the store).
- Helene Meisler's Saturday poll (x.com/Chartfest1, "the next 100 points for the S&P?"):
  one row a week, typed in on the Windows producer once the poll says "Final results",
  with `meisler-week UP VOTES LINK` in the scheduler folder (a copy of
  `server-side/windows/meisler-week.cmd`, built like `aaii-week.cmd`: it runs
  `scripts/add_meisler_poll.py`, then sync-store, push-to-server and the VPS publish). The
  row lands in the marketdata store at `social/meisler_poll/polls.csv`, so no pull is
  needed for new weeks. The first entry seeds that file from
  `src/components/meisler_poll.csv`, the history read on 2026-12-21. The polls are
  public posts; the page shows the shares, vote counts and links.
  The weeks before December 2024 (back to May 2020) are estimates read off a chart she
  posted on 2026-12-20, in `src/components/meisler_poll_chart.csv` (net spread only, no
  votes; `scripts/read_meisler_chart.py` is how). The card joins them from the repo and
  marks them; they are never written to the store file.
  The card's last two blocks (was the majority right) score each poll against the S&P
  500's daily closes, marketdata's `SPX` (^GSPC, fetched by the 17:30 equities task);
  where the store has no `SPX` yet the card draws without them.
- Code: pulled with the app's deploy. A plotly upgrade needs nothing, because the page
  loads the plotly.js release the installed plotly bundles.
- Log: `/var/log/publish_surveys.log`. Each run starts with a `rendering` line.
- `export-sentiment: not written`: a store read came back empty. The published page is
  left as it was. Check the store's newest dates.
- `no params.yaml` / `is not set`: the `.env` or `cotmetrics-config` is missing.
- A push failure is git's own message: root's GitHub key.

## The page opens on a summary (since 2026-12-21)

The page had grown to ten cards, so it now opens on a Summary view: a readings tile for
every survey (BofA cash and Schwab STAX gained one each, with the change from the month
before and no percentile, their hand-kept histories being too short to rank), the
percentiles card, and sentiment against price with its lookback buttons. The buttons
NAAIM, AAII, BofA and Schwab show one survey as before, and All is the long page. The
view rides in the address (`#naaim`, `#aaii`, `#bofa`, `#schwab`, `#all`), and no hash is
the summary. What the summary keeps is marked `data-summary` in
`components/sentiment_static.py`. The file is no smaller: every chart is still in it.

## The address: sentiment.bluemagicai.com (from 2026-12-21)

The page was renamed Investor Sentiment and moved from surveys.bluemagicai.com to
sentiment.bluemagicai.com (Matt added the CNAME record). GitHub Pages serves one custom
domain per repo, so:

- `surveys-dashboard` (the page's Pages repo; its name and the `surveys` beacon key are
  unchanged) now serves sentiment.bluemagicai.com: `publish_surveys.sh` passes
  `--cname sentiment.bluemagicai.com`, so the first publish after the pull moves it.
- The old address is a second, public Pages repo, `surveys-redirect`, holding
  `server-side/surveys-redirect/` (index.html and 404.html send every path to the same
  path on the new address; CNAME surveys.bluemagicai.com). Push it after the first
  publish has moved the domain off `surveys-dashboard`, since GitHub lets one repo hold
  a domain at a time.
