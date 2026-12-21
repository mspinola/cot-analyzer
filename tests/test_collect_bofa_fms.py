"""The BofA survey collector: it reads MaceNews's prose for the survey's own month, passes
over the comparisons, merges without losing history, and writes nothing when it is wrong."""
import datetime as dt
import importlib.util
from pathlib import Path

import pytest

from components import bofa_card

_spec = importlib.util.spec_from_file_location(
    "collect_bofa_fms", Path(__file__).resolve().parents[1] / "scripts" / "collect_bofa_fms.py")
cf = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cf)


def post(date, body, title="BofA Global Research Fund Manager Survey: Something Happened",
         link="https://macenews.com/x/"):
    return {"date": f"{date}T11:04:00", "link": link, "title": {"rendered": title},
            "content": {"rendered": body}}


# Shaped like the December 2026 write-up, with its comparisons placed first to tempt.
DEC = post("2026-12-15", """<p>By Vicki Schmelzer NEW YORK (MaceNews) &#8211; Despite
diminished growth expectations, a cratering inflation outlook has portfolio managers feeling
bullish. In November, a net 32% looked for lower inflation. A net 47% of portfolio managers
this month looked for lower inflation in the year ahead. This compared to a net 32% looking
for lower inflation in November. As a reminder, in April 2026, a net 69% of investors looked
for higher inflation. In December, a net 25% of investors looked for weaker economic growth
in the coming 12 months. Cash levels declined from 3.6% in November to 3.5% in December.
&#8220;FMS cash levels below 3.5% have occurred in just 5 months since 1998,&#8221; the survey
said. In December a net 51% of portfolio managers were overweight global equities, versus a
net 41% overweight in November. In December, the three biggest &#8220;tail risks&#8221; seen
by managers were: &#8220;AI bubble forms&#8221; (35% of those polled), &#8220;AI hyperscaler
credit event&#8221; (34%), and &#8220;Disorderly rise in sovereign yields&#8221; (11%). Last
month, the three biggest &#8220;tail risks&#8221; seen by managers were: &#8220;AI
bubble&#8221; (34% of those polled). In December, fund managers viewed the three &#8220;most
crowded&#8221; trades as &#8220;Long US dollar&#8221; (25% of those polled), &#8220;Long
global semiconductors&#8221; (24%). An overall total of 189 panelists with $547bn in AUM
participated in the BofA Global Research fund manager survey, taken December 4 to December
10, 2026.</p>""")


def test_the_script_and_the_card_agree_on_the_files():
    assert cf.SEED == bofa_card.DATA
    assert cf.STORE_FILE == bofa_card.STORE_FILE
    assert cf.COLUMNS == bofa_card.COLUMNS


def test_a_write_up_parses_for_its_own_month():
    row = cf.parse(DEC)
    assert row == {"month": "2026-12", "published": "2026-12-15", "survey_start": "2026-12-04",
                   "survey_end": "2026-12-10", "cash": "3.5", "equities": "51", "growth": "-25",
                   "inflation": "-47", "crowded": "Long US dollar", "crowded_pct": "25",
                   "tail_risk": "AI bubble forms", "tail_risk_pct": "35",
                   "source": "https://macenews.com/x/"}


def test_older_phrasings_and_number_words():
    p = post("2021-11-16", """A net three percent of those polled this month looked for
stronger world economic growth in the coming year, compared with a net six percent who looked
for weaker growth in October. Inflation jitters dropped, with a net 14% of investors looking
for lower global consumer price inflation. Average cash balances fell to 4.4% in November,
compared to 4.7% in October. A net 58% of portfolio managers were overweight global equities
in November. In April, a net 27% of portfolio managers were underweight global stocks.
In November, the biggest &#8220;tail risks&#8221; feared by portfolio managers were:
&#8220;Inflation&#8221; (33% of those polled), &#8220;Central bank rate hikes&#8221; (22%)
In November, the &#8220;most crowded&#8221; trades deemed by managers were: &#8220;Long Tech
Stocks&#8221; (37% of those polled), &#8220;Long Bitcoin&#8221; (21%).""")
    row = cf.parse(p)
    assert (row["growth"], row["inflation"], row["cash"], row["equities"]) == ("3", "-14", "4.4", "58")
    assert (row["tail_risk"], row["crowded"]) == ("Inflation", "Long Tech Stocks")


def test_a_tie_at_the_top_keeps_both():
    p = post("2026-03-17", """Cash levels rose to 4.3% in March. A net 37% of portfolio managers
were overweight global equities. In March, the &#8220;most crowded&#8221; trades were
&#8220;Long gold&#8221; (35% of those polled), &#8220;Long global semiconductors&#8221; (35%)
and &#8220;Long oil&#8221; (9%).""")
    assert cf.parse(p)["crowded"] == "Long gold; Long global semiconductors"


def test_a_stale_footer_is_not_this_months_dates():
    p = post("2025-03-18", "Cash levels rose to 4.1% in March. A net 6% of portfolio managers "
                           "were overweight global equities. Survey taken February 07-13, 2025.")
    row = cf.parse(p)
    assert row["survey_start"] == row["survey_end"] == ""


def test_corrections_override_what_is_read():
    p = post("2020-04-14", """Global growth expectations improved in April, with a net 2% of
those polled (47% stronger/49% weaker) looking for growth to weaken. Average cash balances
rose to 5.9% in April. In April, a net 27% of portfolio managers were underweight global
stocks.""")
    assert cf.parse(p)["growth"] == "-2"


def test_only_survey_write_ups_are_read():
    assert cf.is_fms(DEC)
    assert cf.is_fms(post("2025-10-14", "", title="BofA Global Research: Managers Dumped Bonds"))
    assert not cf.is_fms(post("2026-12-01", "", title="US Manufacturing in Growth Zone"))


def row(month, **kw):
    r = dict.fromkeys(cf.COLUMNS, "")
    r.update({"month": month, "cash": "3.5", "equities": "40", "crowded": "Long gold",
              "crowded_pct": "30", "source": "https://x", **kw})
    return r


def test_merge_keeps_what_an_article_leaves_blank_and_prints_changes():
    old = [row("2026-11", growth="-14", tail_risk="Typed", tail_risk_pct="20")]
    new = [dict(row("2026-11", growth="-15"), tail_risk="", tail_risk_pct=""), row("2026-12")]
    log = []
    out = cf.merge(old, new, log.append)
    assert [r["month"] for r in out] == ["2026-11", "2026-12"]
    assert out[0]["growth"] == "-15" and out[0]["tail_risk"] == "Typed"
    assert log == ["fms: 2026-11 changed: growth -14 -> -15"]


def test_check_refuses_gaps_and_bad_numbers():
    cf.check([row("2026-11"), row("2026-12")])
    with pytest.raises(cf.Refused):
        cf.check([row("2026-10"), row("2026-12")])
    with pytest.raises(cf.Refused):
        cf.check([row("2026-12", cash="35")])
    with pytest.raises(cf.Refused):
        cf.check([dict(row("2026-12"), crowded_pct="")])


def test_an_article_without_cash_is_refused_unless_its_month_has_another():
    chart = post("2020-11-17", "<p>Most crowded trades chart below.</p>")
    with pytest.raises(cf.Refused):
        cf.read_articles([chart], log=lambda *_: None)
    rows = cf.read_articles([DEC, post("2026-12-15", "chart")], log=lambda *_: None)
    assert len(rows) == 1 and rows[0]["cash"] == "3.5"


def test_collect_writes_the_store_and_then_nothing(tmp_path):
    seed = tmp_path / "seed.csv"
    cf.write_csv(seed, [row("2026-11")])
    target = tmp_path / "store" / cf.STORE_FILE
    log = []
    assert cf.collect(dt.date(2026, 10, 1), target, seed, fetch=lambda since: [DEC], log=log.append)
    assert [r["month"] for r in cf.read_csv(target)] == ["2026-11", "2026-12"]
    assert not cf.collect(None, target, target, fetch=lambda since: [DEC], log=log.append)


def test_the_seed_starts_in_december_2019_and_reads_back():
    rows = cf.read_csv(cf.SEED)
    cf.check(rows)
    assert rows[0]["month"] == "2019-12" and len(rows) >= 85
