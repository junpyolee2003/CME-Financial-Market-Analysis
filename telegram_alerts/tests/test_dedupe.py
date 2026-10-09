from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from src.dedupe import Deduper, extract_numbers, is_actual_print, normalize
from src.models import RawPost
from src.replay import load_samples, to_post

SAMPLES = Path(__file__).parent / "fixtures" / "samples.jsonl"
T0 = datetime(2026, 10, 1, 12, 30, tzinfo=timezone.utc)


def post(text, channel="financialjuice", seconds=0, msg_id=None):
    at = T0 + timedelta(seconds=seconds)
    return RawPost(channel, msg_id or 1000 + seconds, at, at, text)


def run_samples():
    rows = sorted(load_samples(SAMPLES), key=lambda r: r["posted_at"])
    deduper, story_of = Deduper(), {}
    for row in rows:
        story, _ = deduper.process(to_post(row))
        story_of[(row["channel"], row["msg_id"])] = story.id
    return rows, story_of


# normalization -----------------------------------------------------------
@pytest.mark.parametrize("raw, expected", [
    ("‼ BREAKING: UK GDP QOQ ACTUAL 0.5% (FORECAST 0.4%) $MACRO|FJ", "uk gdp qoq actual 0.5% forecast 0.4%"),
    ("🔴 ⚠️ BREAKING: UK GDP QOQ ACTUAL 0.5% (FORECAST 0.4%) $MACRO ...", "uk gdp qoq actual 0.5% forecast 0.4%"),
    ("*OPEC+ LIKELY TO STICK WITH PLAN: DELEGATES (@WalterBloomberg)", "opec+ likely to stick with plan delegates"),
    ("JUST IN: Tesla $TSLA up 5% https://x.com/abc #stocks", "tesla tsla up 5%"),
    ("BREAKING: JUST IN: Gold at $4,500", "gold at 4500"),
])
def test_normalize_strips_decoration_but_keeps_numbers(raw, expected):
    assert normalize(raw) == expected


def test_numbers_are_canonical():
    assert extract_numbers(normalize("Actual 4.410B vs 4.41B, 0.70%, 1,000")) == {"4.41b", "0.7%", "1000"}
    assert extract_numbers(normalize("down $2.69, 2.56%")) == {"2.69", "2.56%"}


def test_actual_versus_expected():
    assert is_actual_print(normalize("US CPI YOY ACTUAL 3.2% (FORECAST 3.1%)"))
    assert not is_actual_print(normalize("US CPI YOY EXPECTED 3.1% AHEAD OF RELEASE"))


# pair rules ---------------------------------------------------------------
def test_same_headline_different_channels_is_duplicate():
    d = Deduper()
    first, new1 = d.process(post("Explosions heard in Ukraine's Kyiv: witness source reports|FJ"))
    second, new2 = d.process(post("EXPLOSIONS HEARD IN UKRAINE'S KYIV: WITNESS SOURCE REPORTS ...", "marketfeed", 20))
    assert new1 and not new2 and first is second
    assert first.sources == [("financialjuice", 0.0), ("marketfeed", 20.0)]


def test_different_numbers_are_different_stories():
    d = Deduper()
    _, a = d.process(post("WTI Crude futures settle at $98.10/bbl, down $2.51, 2.50%.|FJ"))
    _, b = d.process(post("WTI Crude futures settle at $98.10/bbl, down $2.51, 2.52%.|FJ", seconds=5))
    assert a and b


def test_expected_and_actual_never_merge():
    d = Deduper()
    _, a = d.process(post("US CPI YOY EXPECTED 3.1% AHEAD OF RELEASE ...", "marketfeed"))
    _, b = d.process(post("US CPI YOY ACTUAL 3.1% (FORECAST 3.1%, PREVIOUS 3.0%)|FJ", seconds=5))
    assert a and b


def test_short_quote_does_not_merge_into_long_summary():
    d = Deduper()
    _, a = d.process(post("Fed's Williams: The Fed must make sure high inflation does not become entrenched|FJ"))
    long = ("FED'S WILLIAMS SAYS POLICY IS WELL POSITIONED, THE FED MUST MAKE SURE HIGH INFLATION DOES NOT "
            "BECOME ENTRENCHED, AND AI INVESTMENT IS AN INCREASINGLY BIG ISSUE FOR THE OUTLOOK ...")
    _, b = d.process(post(long, "marketfeed", 10))
    assert a and b


def test_window_expires_after_ten_minutes():
    d = Deduper(window_minutes=10)
    _, a = d.process(post("OPEC+ is likely to stick with the plan for steady quotas - Delegates.|FJ"))
    _, b = d.process(post("OPEC+ IS LIKELY TO STICK WITH THE PLAN FOR STEADY QUOTAS - DELEGATES ...", "marketfeed", 601))
    assert a and b


def test_same_channel_repost_adds_no_source():
    d = Deduper()
    story, _ = d.process(post("Brent Crude futures settle at $102.59/bbl, down $2.69, 2.56%.|FJ"))
    d.process(post("BRENT CRUDE FUTURES SETTLE AT $102.59/BBL, DOWN $2.69, 2.56% ...", "marketfeed", 16, 2))
    again, new = d.process(post("BRENT CRUDE FUTURES SETTLE 2.56% LOWER AT $102.59/BBL, DOWN $2.69 ...", "marketfeed", 77, 3))
    assert not new and again is story and not again.changed
    assert [c for c, _ in story.sources] == ["financialjuice", "marketfeed"]


def test_empty_text_is_never_a_duplicate():
    d = Deduper()
    _, a = d.process(post(""))
    _, b = d.process(post("", "marketfeed", 1))
    assert a and b


# fixture file -------------------------------------------------------------
def test_fixture_has_required_cases():
    rows = load_samples(SAMPLES)
    groups = defaultdict(list)
    for row in rows:
        if row["dup_group"]:
            groups[row["dup_group"]].append(row)
    pairs = sum(len(v) - 1 for v in groups.values())
    distinct = {r["distinct_group"] for r in rows if r["distinct_group"]}
    false_positive = [r for r in rows if "!=" in r["note"]]
    assert len(rows) >= 40 and pairs >= 10 and len(distinct) >= 5 and len(false_positive) >= 5


def test_fixture_duplicate_groups_collapse():
    rows, story_of = run_samples()
    groups = defaultdict(set)
    for row in rows:
        if row["dup_group"]:
            groups[row["dup_group"]].add(story_of[(row["channel"], row["msg_id"])])
    assert all(len(ids) == 1 for ids in groups.values()), groups


def test_fixture_numeric_pairs_stay_apart():
    rows, story_of = run_samples()
    groups = defaultdict(set)
    for row in rows:
        if row["distinct_group"]:
            groups[row["distinct_group"]].add(story_of[(row["channel"], row["msg_id"])])
    assert all(len(ids) == 2 for ids in groups.values()), groups


def test_fixture_unlabelled_posts_are_unique():
    rows, story_of = run_samples()
    ids = [story_of[(r["channel"], r["msg_id"])] for r in rows if not r["dup_group"]]
    assert len(ids) == len(set(ids))
