"""Runtime/schedule fixtures only: never train models or inspect 2026 outcomes."""

import json
from datetime import date, datetime, timezone
from pathlib import Path
import pytest
from services.calendar.sources import (
    event,
    parse_ics,
    parse_earnings,
    parse_official_structured,
    parse_cme,
    parse_eia_oil,
    parse_eia_storage,
    parse_cftc,
)
from services.calendar.future import (
    merge_events,
    upcoming,
    nearest_high,
    refresh_source,
    taxonomy_coverage,
)
from services.calendar.taxonomy import TAXONOMY
from services.runtime.store import RuntimeStateStore

ROOT = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 10, 3, tzinfo=timezone.utc)


@pytest.mark.parametrize(
    "subtype",
    [
        s
        for s in TAXONOMY
        if TAXONOMY[s][0] in {"POLITICAL_FISCAL_POLICY", "GEOPOLITICAL"}
        or s.startswith("OPEC")
    ],
)
def test_full_taxonomy_uses_common_merge_rails_and_next_event(subtype):
    category, _, sources = TAXONOMY[subtype]
    source = sources[0]
    events = parse_official_structured(
        json.dumps(
            {
                "events": [
                    {
                        "event_subtype": subtype,
                        "scheduled_date": "2026-10-05",
                        "source_identifier": "official-document-1",
                    }
                ]
            }
        ),
        source,
    )
    assert len(events) == 1
    e = events[0]
    assert e["event_type"] == category and e["political_direction_mapping"] is None
    assert all(
        e[k] is None
        for k in (
            "scheduled_at",
            "scheduled_time_kst",
            "actual",
            "revised",
            "consensus",
            "surprise",
        )
    )
    merged = merge_events([], events + events)
    assert (
        len(merged) == 1
        and upcoming(merged, 7, NOW) == merged
        and upcoming(merged, 30, NOW) == merged
    )
    assert nearest_high(merged, NOW)["event_id"] == e["event_id"]


def test_policy_same_day_different_documents_are_not_collapsed():
    rows = [
        {
            "event_subtype": "LEGISLATIVE_VOTE",
            "scheduled_date": "2026-10-05",
            "source_identifier": x,
        }
        for x in ["bill-A", "bill-B"]
    ]
    events = parse_official_structured(json.dumps({"events": rows}), "legislation")
    assert (
        len({e["event_id"] for e in events}) == 2 and len(merge_events([], events)) == 2
    )


def test_publication_date_is_never_an_effective_or_scheduled_date():
    assert (
        parse_official_structured(
            json.dumps(
                {
                    "events": [
                        {
                            "event_subtype": "SANCTION_EFFECTIVE",
                            "publication_date": "2026-10-05",
                        }
                    ]
                }
            ),
            "sanctions",
        )
        == []
    )
    assert (
        parse_official_structured(
            "<html>2026-10-05 sanctions mentioned</html>", "sanctions"
        )
        == []
    )


def test_all_categories_remain_when_every_source_is_unavailable():
    rows = taxonomy_coverage([], [])
    assert {r["event_subtype"] for r in rows} == set(TAXONOMY)
    assert all(r["coverage_status"] == "COVERAGE_UNAVAILABLE" for r in rows)


@pytest.mark.parametrize(
    "start,expected",
    [
        ("DTSTART;VALUE=DATE:20261005", None),
        ("DTSTART:20261005T083000", None),
        ("DTSTART;TZID=America/New_York:20261005T083000", "2026-10-05T21:30:00+09:00"),
        ("DTSTART;TZID=America/New_York:20261105T083000", "2026-11-05T22:30:00+09:00"),
        ("DTSTART:20261005T230000Z", "2026-10-06T08:00:00+09:00"),
    ],
)
def test_verified_ics_times_dst_and_date_only(start, expected):
    e = parse_ics(
        "BEGIN:VEVENT\n" + start + "\nSUMMARY:Consumer Price Index\nEND:VEVENT", "bls"
    )[0]
    assert e["scheduled_time_kst"] == expected
    if expected is None:
        assert e["scheduled_at"] is None


def test_earnings_session_precision_does_not_invent_time():
    rows = parse_earnings(
        {
            "earningsCalendar": [
                {"symbol": s, "date": "2026-10-05", "hour": "amc"}
                for s in ["GOOG", "GOOGL", "MSFT", "NVDA", "AAPL"]
            ]
        }
    )
    # GOOG/GOOGL are two securities for the same issuer earnings event.
    assert len(merge_events([], rows)) == 4
    assert len({e["event_id"] for e in rows}) == 5
    assert all(
        e["time_precision"] == "AMC"
        and e["scheduled_at"] is None
        and e["consensus"] is None
        for e in rows
    )


def test_failure_preserves_last_good_and_other_source(tmp_path, monkeypatch):
    monkeypatch.setenv("FRED_API_KEY", "fixture-only-not-a-secret")
    store = RuntimeStateStore(tmp_path)
    ok = refresh_source(
        "fred_calendar",
        store,
        NOW,
        lambda url, params: json.dumps(
            {
                "release_dates": [
                    {"date": "2026-10-05", "release_id": params["release_id"]}
                ]
            }
        ),
    )
    assert ok["status"] == "VERIFIED_FUTURE_SCHEDULE"

    def failed(*args):
        raise OSError("unsafe URL must not appear in error output")

    bad = refresh_source("fred_calendar", store, NOW, failed)
    assert bad["events"] == ok["events"] and bad["status"] == "SOURCE_ERROR"
    assert "unsafe URL" not in json.dumps(bad)
    other = refresh_source("bea", store, NOW, failed)
    assert merge_events([], bad["events"]) and other["status"] == "SOURCE_ERROR"


def test_merge_retains_historical_result_and_verified_schedule():
    future = event("fred_calendar", "CPIAUCSL", "CPI", "2026-10-05")
    official = event(
        "bls", "CPIAUCSL", "CPI", "2026-10-05", hour=(8, 30), zone="America/New_York"
    )
    history = {
        **future,
        "source_role": "OFFICIAL_RELEASE_HISTORY",
        "status": "RELEASED",
        "actual": 3.1,
        "verification_status": "VERIFIED_HISTORICAL_RELEASE",
    }
    rows = merge_events([history], [future, official])
    assert len(rows) == 1 and rows[0]["actual"] == 3.1 and rows[0]["scheduled_at"]
    assert nearest_high(rows, NOW) is None


def test_exact_kst_boundary_and_stale_excluded_from_topbar():
    e = event(
        "cftc_schedule",
        "CFTC_COT",
        "COT",
        "2026-10-03",
        hour=(15, 30),
        zone="America/New_York",
    )
    assert e["display_date"] == "2026-10-04" and nearest_high([e], NOW) == e
    assert nearest_high([{**e, "freshness_status": "STALE"}], NOW) is None


def test_cme_only_explicit_standard_and_micro_product_rows():
    symbols = ["NQ", "MNQ", "GC", "MGC", "SI", "SIL", "CL", "MCL", "NG", "MNG"]
    rows = parse_cme(
        json.dumps(
            {
                "events": [
                    {
                        "product_symbol": s,
                        "event_type": "FIRST_NOTICE",
                        "date": "2026-10-05",
                    }
                    for s in symbols + ["QQQ"]
                ]
            }
        )
    )
    assert len(rows) == 10 and all(e["scheduled_at"] is None for e in rows)


def test_scheduler_failure_is_module_local(tmp_path):
    from services.runtime.scheduler import SCHEDULES, run_once

    class Manager:
        store = RuntimeStateStore(tmp_path)

        def __getattr__(self, key):
            def run():
                if key == "update_calendar":
                    raise ValueError("fixture")
                return {"status": "SUCCESS"}

            return run

    r = run_once(Manager())
    assert {"fred", "eia", "cftc", "sec", "calendar", "context"} <= set(SCHEDULES)
    assert r["calendar"]["status"] == "FAILED" and all(
        r[s]["status"] == "SUCCESS" for s in SCHEDULES if s != "calendar"
    )


def test_windows_312_is_checked_before_venv_and_backed_up():
    s = (ROOT / "setup.ps1").read_text(encoding="utf-8-sig")
    assert "py -3 " not in s and "@('-3.12')" in s
    assert "sys.version_info[:2] == (3, 12)" in s and s.index(
        "Test-Python312"
    ) < s.index("-m venv")
    assert "Move-Item -LiteralPath $taskVenv" in s and "ReparsePoint" in s
    assert "Remove-Item" not in s and "Python.Python.3.12" in s
    assert (
        "if (-not (Test-Path -LiteralPath $taskEnv))" in s and "npm.cmd run build" in s
    )


def test_every_previously_agreed_subtype_is_preserved_read_only():
    from services.calendar.taxonomy import GOVERNED_REGISTRY

    required = {s for f in GOVERNED_REGISTRY["families"] for s in f["subtypes"]}
    assert required <= set(TAXONOMY)
    assert required <= {r["event_subtype"] for r in taxonomy_coverage([], [])}
