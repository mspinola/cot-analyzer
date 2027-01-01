"""The news beside the Nasdaq's highs and lows: the hand-kept notes on the internals page.

`NOTES` is the whole dataset. Each note is a session, a short label for the chart, a
sentence or two, and two facts about it:

- `turn`: "high" or "low" when the session is one of QQQ's turning points, else "". A
  turn is a daily high or low that a move of `SWING` or more followed (`turns`), so the
  list of turns is measured and only the words are written by hand.
- `kind`: NEWS when something happened that day (or the next session, and then the text
  says so), STORY when no headline marks the session and the note is what the market was
  talking about at the time. The page draws the two differently, because "nothing
  happened, and this was the mood" is a different statement from "this happened".

**No note says the news caused the move.** Nothing here has been tested; a note is what
was in the air. Keep the wording to what happened, in this page's own words: never a
publisher's or a commentator's sentence, and never who said it.

To add one, append it in date order. `missing_turns` names the turns with no note yet,
and scripts/export_internals_page.py prints them on every build.
"""
from __future__ import annotations

import os
from datetime import date
from pathlib import Path
from typing import NamedTuple

NEWS, STORY = "news", "story"
HIGH, LOW = "high", "low"
#: A swing this size makes the high or low before it a turn.
SWING = 0.06
#: The first session the notes cover: turns before it are not expected to have one.
START = "2026-01-02"
#: Names the file that holds the last session the weekly news check covered.
CHECKED_ENV = "INTERNALS_NEWS_CHECKED"


class Note(NamedTuple):
    date: str       # the session, YYYY-MM-DD
    label: str      # on the chart, 26 characters at most
    text: str       # one or two sentences
    kind: str = NEWS
    turn: str = ""


NOTES = (
    Note("2026-01-20", "Greenland tariffs",
         "President Trump's push to take over Greenland, and the tariff threats that came with it, "
         "rattled stocks after the long weekend."),
    Note("2026-01-28", "ASML beats, then fades",
         "ASML beat and raised its guidance, rallied, and closed lower: an early case of good AI "
         "news that did not lift the stock. The Fed's decision that day was in line.", STORY, HIGH),
    Note("2026-01-30", "Warsh named Fed chair",
         "Kevin Warsh was picked as the next Fed chair, seen as the most hawkish of the candidates. "
         "Gold and silver crashed the same day."),
    Note("2026-02-26", "Nvidia sold on earnings",
         "Nvidia fell after its earnings report and the other large technology stocks fell with it."),
    Note("2026-03-02", "Iran war begins",
         "The first session after the US and Israel struck Iran over the weekend."),
    Note("2026-03-30", "Low of the Iran war",
         "A rally on hopeful war news failed and stocks closed at a new low for the war. The next "
         "day President Trump, and then Iran, backed down, and stocks jumped.", NEWS, LOW),
    Note("2026-04-08", "Iran ceasefire",
         "A ceasefire in the Iran war was announced: oil plunged and stocks jumped."),
    Note("2026-06-03", "AI boom at full pitch",
         "QQQ had risen by about a third in two months, and the talk was of an AI boom still in its "
         "early innings. Two days later Broadcom's strong report was sold.", STORY, HIGH),
    Note("2026-06-05", "Broadcom sold on a beat",
         "Broadcom beat and raised its guidance, the stock fell anyway, and AI stocks fell hard with "
         "it."),
    Note("2026-06-09", "War headlines at the low",
         "News of an escalation in the Iran war landed around midday, at the bottom of a sharp "
         "selloff.", NEWS, LOW),
    Note("2026-06-12", "SpaceX goes public",
         "SpaceX began trading after an offering that drew several times more orders than shares."),
    Note("2026-06-17", "Warsh's first Fed meeting",
         "Kevin Warsh's first press conference as Fed chair was read as hawkish, and traders brought "
         "forward the rate hikes they expected."),
    Note("2026-06-22", "Korea's AI trade cracks",
         "Korea's stock index, heavy with memory chip makers, peaked the same day. It fell about 10% "
         "the next day and pulled US stocks down with it.", NEWS, HIGH),
    Note("2026-07-16", "TSMC sold on a beat",
         "TSMC reported record profit and raised its outlook for the year, and the Nasdaq fell."),
    Note("2026-07-29", "A big AI fund sells out",
         "Situational Awareness, a large AI-focused hedge fund, was reported to be seeking capital "
         "after the chip selloff. The next day it was reported to have sold its whole stock book. "
         "The Fed held rates the same afternoon.", NEWS, LOW),
    Note("2026-08-27", "Nvidia beats again",
         "Nvidia's report after the previous close brought another strong quarter and strong "
         "guidance."),
    Note("2026-08-28", "Hawkish Jackson Hole",
         "The Fed chair's Jackson Hole speech was taken as more hawkish than expected."),
    Note("2026-09-16", "Fed raises rates",
         "The Fed raised rates by a quarter point and signaled more to come."),
    Note("2026-10-06", "AI beats stop working",
         "The year's high came with no headline. Two days later record early results from Samsung "
         "and TSMC failed to lift the Nasdaq, and OpenAI's revenue was reported to be running "
         "about $20 billion below expectations.", STORY, HIGH),
    Note("2026-10-14", "Hot CPI",
         "Inflation came in a little hotter than expected after stocks had run up into the report."),
    Note("2026-10-22", "Tesla and Meta sold",
         "Tesla and Meta reported good results and guidance, and the Nasdaq fell anyway."),
    Note("2026-10-30", "Weak tech earnings",
         "Intel, Amazon and SanDisk disappointed after the previous close, going into election "
         "week."),
    Note("2026-11-04", "Midterms",
         "Stocks rallied the day after the midterm elections, a Democratic sweep that was expected "
         "but larger than expected."),
    Note("2026-11-05", "Post-election selloff",
         "The rally reversed in a day. Part of the talk was that the new Congress would slow the "
         "building of AI data centers.", NEWS, LOW),
    Note("2026-11-11", "Huang resigns next day",
         "The rebound peaked the day before Jensen Huang resigned as Nvidia's chief executive.",
         NEWS, HIGH),
    Note("2026-11-18", "Nvidia sold on a beat",
         "Nvidia beat and raised its guidance under its new chief executive, and the stock closed "
         "lower."),
    Note("2026-11-19", "Anthropic goes public",
         "Anthropic began trading. The Nasdaq turned a large overnight gain into a large loss."),
    Note("2026-11-20", "SEC probe of Nvidia",
         "The SEC's inquiry into Nvidia, first reported on November 17, was said to be looking at "
         "possible accounting issues, and the stock tumbled.", NEWS, LOW),
    Note("2026-11-23", "Huang returns",
         "Nvidia brought Jensen Huang back as chief executive and the Nasdaq surged at the open.",
         NEWS, HIGH),
    Note("2026-11-25", "Selling dries up",
         "No headline. Stocks fell from the open, turned around noon on no news, and kept rising "
         "into the Thanksgiving weekend.", STORY, LOW),
    Note("2026-12-03", "OpenAI worry next day",
         "The rebound peaked the day before a report that OpenAI's revenue was falling short, and a "
         "weak jobs report the same morning.", NEWS, HIGH),
    Note("2026-12-10", "Fed signals more hikes",
         "The Fed had raised rates the afternoon before and projected more hikes for 2027. The "
         "Nasdaq jumped on a mild inflation report, then fell for the rest of the day."),
    Note("2026-12-15", "Oracle eases AI fears",
         "Oracle's strong results, out after the previous close, calmed worries about how AI is "
         "being financed. The Nasdaq made its low and rose about 4% two days later.", NEWS, LOW),
    Note("2026-12-17", "Nvidia up 11%",
         "The Nasdaq rose more than 4% and Nvidia about 11%. President Trump was reported to be open "
         "to selling China less advanced AI chips, and the Commerce Secretary defended the handling "
         "of chip exports before the Senate."),
    Note("2026-12-22", "Curbs on chips to China",
         "Chip stocks fell the day after Congress finished passing a bill to tighten limits on AI "
         "chip exports to China. President Trump criticized the bill, then said on December 27 that "
         "it would become law without a signature."),
)


def turns(dates, highs, lows, swing=SWING):
    """QQQ's turning points: `[(date, HIGH or LOW), ...]`, oldest first.

    A high is a turn once a low at least `swing` below it has followed, and a low once a
    high at least `swing` above it has, alternating. The newest extreme is not one until
    that move has happened, so the last turn is always confirmed by what came after it.
    """
    out, hi, lo, way = [], 0, 0, 0
    for i in range(len(dates)):
        if way >= 0 and highs[i] >= highs[hi]:
            hi = i
        if way <= 0 and lows[i] <= lows[lo]:
            lo = i
        if way >= 0 and i > hi and lows[i] <= highs[hi] * (1 - swing):
            out.append((dates[hi], HIGH))
            way, lo = -1, min(range(hi + 1, i + 1), key=lambda k: lows[k])
        elif way <= 0 and i > lo and highs[i] >= lows[lo] * (1 + swing):
            out.append((dates[lo], LOW))
            way, hi = 1, max(range(lo + 1, i + 1), key=lambda k: highs[k])
    return out


def history_turns(history):
    """`turns` of the page's own price bars (a `HeadwindHistory`), or [] without them.
    A session with no bar stands at its close."""
    if history is None or history.bars is None:
        return []
    bars = [b if b is not None else (c,) * 4 for b, c in zip(history.bars, history.price)]
    return turns(history.dates, [b[1] for b in bars], [b[2] for b in bars])


def checked_through(env=None):
    """The last session the weekly news check covered with nothing left to add, as
    YYYY-MM-DD, or None when it is not known: no file, or one that does not hold a date."""
    path = (os.environ if env is None else env).get(CHECKED_ENV)
    if not path:
        return None
    try:
        return date.fromisoformat(Path(path).read_text().strip()).isoformat()
    except (OSError, ValueError):
        return None


def missing_turns(history, notes=NOTES):
    """The turns since START that no note marks as that turn: what is left to write."""
    have = {(n.date, n.turn) for n in notes}
    return [t for t in history_turns(history) if t[0] >= START and t not in have]


def stale_turns(history, notes=NOTES):
    """Notes that call their session a turn when the bars no longer do. Measured over the
    sessions the history holds, so a short history accuses nobody."""
    found = set(history_turns(history))
    if not found:
        return []
    return [(n.date, n.turn) for n in notes
            if n.turn and history.dates[0] <= n.date <= history.dates[-1] and (n.date, n.turn) not in found]
