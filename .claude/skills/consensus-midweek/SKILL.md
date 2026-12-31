---
name: consensus-midweek
description: Build the Wednesday-night midweek check (consensus/midweek/<date>.json): which of Sunday's consensus calls have moved since, from Monday-to-Wednesday coverage. Opens a pull request and merges it once CI passes. Run on Matt's Mac, Wednesdays at 9 PM ET; the midweek scheduled task calls this.
---

# Midweek consensus check

Goal: one small file, `consensus/midweek/<date>.json`, that answers "has the crowd changed
its mind since Sunday?". It is shown as one card under the bottom line of Sunday's page
(docs/consensus-publishing.md, "Midweek check"). It is **not** a snapshot: no stance rows,
no scoreboard, no stories. Sunday 2 PM ET stays the scored week, and the year page never
sees this file.

Everything in `.claude/skills/consensus-weekly/SKILL.md` under "Rules that never bend"
applies here too, with one exception: this job merges its own pull request (section 5; Matt,
Dec 31, 2026). Never push to main directly, nothing changed on the VPS, paid sources paraphrased in a line, no claude.ai links, no HTML, one name per asset.

## 0. Should this run at all?

1. `DATE` = today. Stop and report if today is Sunday (the weekly job's day).
2. `SINCE` = the most recent Sunday. `git fetch origin`. Stop and report if
   `consensus/$SINCE.json` is **not** on `origin/main` (there is nothing to compare
   against: Sunday's pull request has not merged), or if `consensus/midweek/$DATE.json` or
   a branch `consensus/midweek-$DATE` already exists on origin.

## 1. Branch and gather

`git switch -c consensus/midweek-$DATE origin/main` (in the task's worktree), then:

```bash
CONSENSUS_VPS=root@bluemagicai.com $PY scripts/consensus_gather.py --midweek
```

It writes `~/.cache/consensus-weekly/midweek-$DATE/`: `INDEX.md`, one file per voice with
its items since Sunday morning, and `retail_social.json` (the collector's summary of the
week so far, worked out on the Mac from the raw tables the marketdata store's sync
delivers, `social/retail_social/ape.csv` and `stocktwits.csv`; the VPS is asked only
while that copy does not exist). `INDEX.md` says how fresh the copy is: the store
exports once a night, so on a Wednesday evening it normally reaches Tuesday. If it says
STALE, say in the check that retail social was not read past that day. Keep the folder: Sunday's run reads it for the
headlines that short feeds (Bloomberg, Yahoo, busy YouTube channels) will have dropped.

Bloomberg is the best three-day read: the gather saves the Monday-to-Wednesday podcast
transcripts (Surveillance, Daybreak, Bloomberg Intelligence, Odd Lots) under `voices/bloomberg/`. Read the titled
Surveillance episodes and Daybreak, and note per asset whether the tone has moved since
Sunday; it counts as one voice toward the three a change needs, and its turn in tone can
be named in the summary line. Paraphrase only.

## 2. Read, lightly

This is a 15-minute job, not the Sunday read. In this order, and stop when time is up:

1. **CNBC Fast Money**, Monday to Wednesday (Matt's priority; audioscrape transcripts).
2. **Feed items and video titles** for every voice that posted: titles and excerpts, and
   open only a post that clearly states a market call.
3. **Paid files saved since Sunday** (42 Macro, am/FX), if any are listed.
4. **Retail social**: `retail_social.json` against Sunday's retail rows.
5. **Mail to-dos** (`mail: <search>`; George Tkaczuk's Weekend Report): Sunday's issue
   normally arrives before the weekly job. Only when Sunday's coverage note says an
   older issue was scored: read the fresh one with the Gmail connector (read only),
   count it as a voice that has spoken since Sunday, and say so if his market read
   changed from the scored one.

Skip the browser to-dos other than Fast Money and the mail to-dos above, the surveys (AAII lands Thursday morning
and NAAIM around noon Thursday, so neither is new on a Wednesday) and anything that needs
a long read. Count the voices you actually read: that is `read`; `of` is the list's size.

## 3. Decide what moved

Open `consensus/$SINCE.json`. For each asset it scored, compare Sunday's call (the
majority and share the page computes: `PYTHONPATH=src $PY -c "import json,consensus_page
as cp; [print(a['asset'], a['label'], a['n']) for a in cp.agreement(json.load(open(
'consensus/$SINCE.json'))['stances'])]"`) with what the same voices are saying now.

A call has **moved** only when all three hold:

- at least **three** voices have spoken to the asset since Sunday,
- their balance points a different way from Sunday's call: bullish to bearish or the
  reverse, a majority that has broken into a split, or a split that has become a majority,
- and it is not one loud voice: a single dissenter is a note for `holding`, not a change.

Three days is a thin sample and midweek noise swings back. When in doubt, it has not moved.
Most weeks should have zero to two changes; none is a normal, useful answer.

## 4. Write `consensus/midweek/$DATE.json`

```json
{
  "schema": 1,
  "date": "2026-12-23",
  "since": "2026-12-20",
  "period": "Dec 21–23, 2026",
  "summary": "One or two sentences: what changed since Sunday, or that nothing did and why.",
  "changes": [
    {"asset": "Gold", "was": "🟢 Bullish", "now": "Split, leans bearish",
     "why": "One reason, under 90 characters, naming who moved"}
  ],
  "holding": "One line on the calls that were tested and held, and any lone dissenter.",
  "watch": ["Label: what could move a call before Sunday (dated events only)"],
  "read": 18,
  "of": 44
}
```

- `asset`: spelled as in Sunday's stance rows. `was`: Sunday's call, with its marker
  (🟢 🔴, none for a split). `now`: the midweek lean in the same words the page uses
  ("🔴 Bearish", "Split", "Split, leans bullish", "Mostly neutral").
- `changes` is `[]` when nothing moved. Keep `summary` and `holding` either way.
- `watch`: at most three, each with a date. Verify every date; drop what you cannot.
- No numbers from AAII or NAAIM, no trade ideas from paid letters.

## 5. Check, commit, pull request, merge

```bash
PYTHONPATH=src $PY scripts/consensus_check.py consensus/midweek/$DATE.json
```

Fix every error; read every warning. Commit only that file, push the branch and open a
pull request titled `Consensus midweek check: $DATE`. Body: the summary, the changes as a
short list (or "No call has moved"), voices read, and anything you could not reach.

Then merge it (`gh pr merge <number> --squash`), only when all of these hold:

- the pull request changes exactly one file, `consensus/midweek/$DATE.json`,
- `consensus_check.py` reports 0 errors,
- every CI check has finished and passed, and GitHub says it is mergeable.

Just before merging, look once more for Fast Money transcripts that were missing earlier;
if one has appeared, read it and update the file if it changes anything. If a condition
does not hold, leave the pull request open and say why. The VPS's hourly job publishes the
merged file, so the card shows within the hour. Report the link and whether it merged.
