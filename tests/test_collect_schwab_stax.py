"""The STAX collector: it reads a release the way Schwab prints it, merges without losing
history, and writes nothing when a release or the file would be wrong."""
import importlib.util
from pathlib import Path

import pytest

from components import stax_card

_spec = importlib.util.spec_from_file_location(
    "collect_schwab_stax", Path(__file__).resolve().parents[1] / "scripts" / "collect_schwab_stax.py")
cs = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cs)


def release(date, body, headline="Schwab Trading Activity Index™: STAX Score Dips",
            link="/news-details/2026/x/default.aspx"):
    return {"PressReleaseDate": f"{date} 12:30:00", "Headline": headline, "Body": body,
            "LinkToDetailPage": link}


NOV = release("12/07/2026", """<style>.q4default {}</style><p>Key Takeaways: The Schwab
Trading Activity Index&trade; (STAX) decreased to 56.00 in November, down from its score of
61.94 in October. Schwab clients net sold 10 of 11 sectors.</p>
<p>Popular names bought by Schwab clients during the November period included:</p>
<ul><li>NVIDIA Corp. (NVDA)</li><li>Space Exploration Technologies Corp. (SPCX)</li>
<li>Anthropic, PBC (ANT)</li><li>Micron Technology, Inc. (MU)</li><li>Alphabet Inc. (GOOGL/GOOG)</li></ul>
<p>Names net sold by Schwab clients during the period included:</p>
<ul><li>Apple Inc. (AAPL)</li><li>Tesla Inc. (TSLA)</li><li>Amazon.com Inc. (AMZN)</li>
<li>Meta Platforms Inc. (META)</li><li>Berkshire Hathaway Inc. (BRK.B)</li></ul>
<p>About the STAX The STAX value is calculated ... (STAX) 2025 In Review (NVDA)</p>""")

LAUNCH = release("01/11/2024", """Schwab today introduced the Schwab Trading Activity Index
(STAX), a score generally ranging from 35-70. December Insights The STAX score for December
2023 reads 44.56, an increase from the November score of 43.64. Popular names bought by
Schwab clients during the period included: Pfizer Inc. (PFE) Alibaba Group Holding Ltd.
(BABA) NVIDIA Corp. (NVDA) Microsoft Corp. (MSFT) Exxon Mobil Corp. (XOM) Names net sold by
Schwab clients during the period included: Apple Inc. (AAPL) Meta Platforms Inc. (META)
Tesla Inc. (TSLA) Block Inc. (SQ) Home Depot Inc. (HD) 2023 in Review The STAX ended 2022""",
                 headline="Introducing the Schwab Trading Activity Index™")


def test_the_script_and_the_card_agree_on_the_files():
    assert cs.SEED == stax_card.DATA
    assert cs.STORE_FILE == stax_card.STORE_FILE
    assert cs.COLUMNS == stax_card.COLUMNS


def test_a_monthly_release_parses():
    row = cs.parse(NOV)
    assert row == {"month": "2026-11", "published": "2026-12-07", "score": "56.00",
                   "bought": "NVDA SPCX ANT MU GOOGL", "sold": "AAPL TSLA AMZN META BRK.B",
                   "source": "https://pressroom.aboutschwab.com/news-details/2026/x/default.aspx",
                   "prior": "61.94"}


def test_the_launch_release_parses():
    row = cs.parse(LAUNCH)
    assert (row["month"], row["score"], row["prior"]) == ("2023-12", "44.56", "43.64")
    assert row["bought"] == "PFE BABA NVDA MSFT XOM" and row["sold"] == "AAPL META TSLA SQ HD"


def test_a_release_naming_another_month_is_refused():
    bad = dict(NOV, PressReleaseDate="01/05/2027 12:30:00")
    with pytest.raises(cs.Refused):
        cs.parse(bad)


def test_merge_fills_the_month_before_only_when_empty_and_reports_changes():
    logged = []
    old = [{"month": "2026-10", "published": "2026-11-09", "score": "61.94", "bought": "A B C D E",
            "sold": "F G H I J", "source": "https://x"}]
    rows = cs.merge(old, [cs.parse(NOV)], logged.append)
    assert [r["month"] for r in rows] == ["2026-10", "2026-11"] and rows[0] == old[0]
    assert not logged
    rows = cs.merge([], [cs.parse(LAUNCH)], logged.append)
    assert [(r["month"], r["score"], r["bought"]) for r in rows] == [
        ("2023-11", "43.64", ""), ("2023-12", "44.56", "PFE BABA NVDA MSFT XOM")]
    changed = dict(old[0], month="2026-11", score="55.00")
    cs.merge([changed], [cs.parse(NOV)], logged.append)
    assert logged and "2026-11 changed" in logged[0]


def test_collect_seeds_the_store_and_writes_nothing_on_a_bad_file(tmp_path):
    target = tmp_path / cs.STORE_FILE
    assert cs.collect([2026], target, cs.SEED, fetch=lambda y: [NOV], log=lambda m: None) is False \
        or target.exists()
    assert target.read_text() .startswith("month,published,score,bought,sold,source\n")
    assert cs.collect([2026], target, target, fetch=lambda y: [NOV], log=lambda m: None) is False
    before = target.read_text()
    gap = dict(NOV, PressReleaseDate="03/02/2027 12:30:00",
               Body=NOV["Body"].replace("November", "February").replace("October", "January"))
    with pytest.raises(cs.Refused):
        cs.collect([2027], target, target, fetch=lambda y: [gap], log=lambda m: None)
    assert target.read_text() == before


def test_the_seed_is_a_good_file():
    cs.check(cs.read_csv(cs.SEED))
