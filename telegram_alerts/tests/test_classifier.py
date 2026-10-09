from pathlib import Path

import pytest

from src.classifier import OTHER, RELEVANT, URGENT, Classifier
from src.replay import load_samples

SAMPLES = Path(__file__).parent / "fixtures" / "samples.jsonl"


@pytest.fixture(scope="module")
def clf():
    return Classifier.from_file()


def test_fixture_expected_tags(clf):
    wrong = [(r["text"][:60], r["expect_tags"], clf.tags(r["text"]))
             for r in load_samples(SAMPLES) if r["expect_tags"] is not None
             and sorted(clf.tags(r["text"])) != sorted(r["expect_tags"])]
    assert wrong == []


@pytest.mark.parametrize("text", [
    "Goldman Sachs raises year-end S&P 500 target to 7,400",
    "Silver Lake nears $12 billion deal to buy software maker",
    "SILVERGATE CAPITAL SHARES HALTED PENDING NEWS",
    "US RETAIL GAS PRICES AT THE PUMP HIT $4.10 A GALLON",
    "Golden State Warriors sign new coach",
    "Malaysia palm oil futures rise on export demand",
])
def test_false_positive_bait_gets_no_product(clf, text):
    assert [t for t in clf.tags(text) if t != "MACRO"] == []


def test_gaza_is_not_natural_gas(clf):
    assert clf.tags("Gaza ceasefire talks resume in Cairo") == ["MACRO"]


@pytest.mark.parametrize("text, expected", [
    ("NQ futures extend losses", ["NQ"]),
    ("nq is a typo here", []),
    ("META: releases forum app", ["NQ"]),
    ("Meta shares rise", ["NQ"]),
    ("a meta analysis of studies", []),
    ("OPEC+ agrees to cut", ["CL"]),
    ("Spot silver and gold rally", ["GC", "SI"]),
    ("Henry Hub natural gas futures", ["NG"]),
])
def test_case_and_symbols(clf, text, expected):
    assert clf.tags(text) == expected


def test_priority_rules(clf):
    assert clf.classify("US CPI YOY ACTUAL 3.2% (FORECAST 3.1%)").priority == URGENT          # high impact + number
    assert clf.classify("CPI preview: what to watch").priority == RELEVANT                     # no number
    assert clf.classify("‼ BREAKING: JAPANESE INDUSTRIAL OUTPUT ACTUAL -1.7%").priority == URGENT
    assert clf.classify("Henry Hub natural gas futures plunge 6%").priority == URGENT         # product + move word
    assert clf.classify("Stocks plunge as tech sells off").priority == OTHER                   # move word, no product
    assert clf.classify("Tesla secures credit facility").priority == RELEVANT
    assert clf.classify("UK mortgage approvals 55K").priority == OTHER


def test_channel_can_disable_breaking(clf):
    text = "BREAKING: Bitcoin falls nearly $2,000 in 20 minutes as levered longs are liquidated"
    assert clf.classify(text).priority == URGENT
    assert clf.classify(text, breaking_is_urgent=False).priority == OTHER


def test_event_window_promotes_posts_sharing_the_event_tag(clf):
    assert clf.classify("Oil traders brace for EIA data").priority == RELEVANT
    assert clf.classify("Oil traders brace for EIA data", event_tags={"CL"}).priority == URGENT
    assert clf.classify("Oil traders brace for EIA data", event_tags={"NG"}).priority == RELEVANT
    assert clf.classify("Fed's Waller speaks on payments", event_tags={"MACRO"}).priority == URGENT


def test_header(clf):
    assert clf.classify("Spot silver and gold rally").header() == "[금][은]"
    assert clf.classify("WTI crude and Nasdaq slide after Fed minutes").header() == "[WTI][나스닥][매크로]"
    assert clf.classify("Henry Hub natural gas futures jump").header() == "[천연가스]"
    assert clf.classify("UK mortgage approvals").header() == ""      # no tags, no priority icon


def test_overrides_add_and_remove(clf):
    local = Classifier.from_file(overrides=[("CL", "Strait of Hormuz", "add"), ("CL", "Iran", "rm")])
    assert "CL" in local.tags("Tanker traffic resumes in Strait of Hormuz")
    assert "CL" not in local.tags("Iran says talks continue")
    assert "CL" in clf.tags("Iran says talks continue")  # the shared instance is untouched


def test_headlines_missed_on_2026_10_07_are_tagged():
    c = Classifier.from_file()
    assert c.classify("AMD CEO: Samsung and SK Hynix are important for long-term supply chain|FJ").tags == ["NQ"]
    assert "MACRO" in c.classify("New 24-year high for the 10Y Note Yield and the S&P 500 is up").tags
    assert "MACRO" in c.classify("BNP WARNS AXING 20-YEAR TREASURY COULD BACKFIRE").tags
    # link-only post: the headline is in the URL slug
    link = "https://investinglive.com/news/economic-data-spotlight-us-jobless-claims-to-test-whether-weak-payrolls"
    assert "MACRO" in c.classify(link).tags
    assert c.classify("PORSCHE TO RAISE TOP MODEL PRICES BY UP TO 20% - FT").priority == "other"
