"""Narrow native-calendar hotfix contracts; never invokes research runners."""

from __future__ import annotations

import csv
import json
from datetime import datetime, timezone
from pathlib import Path

import pytest
from urllib.error import HTTPError

from services.calendar.future import refresh_source, _annotate_schedule_changes
from services.calendar.sources import (
    FED_G17_FEED_URL,
    ISM_RELEASE_CALENDAR_URL,
    ISM_REPORTS_URL,
    SOURCES,
    load_current_earnings_universe,
    official_ism_schedule_urls,
    parse_earnings,
    parse_alpha_vantage_earnings_csv,
    parse_g17,
    parse_ism,
    parse_bls_schedule,
    parse_fec_elections,
    parse_ics,
    parse_issuer_earnings_ir,
    official_ir_detail_urls,
    merge_earnings_sources,
    parse_treasury_auctions,
    parse_treasury_refunding,
    parse_treasury_debt_limit,
    parse_congress_floor,
    parse_explicit_policy_dates,
    parse_official_policy_announcement,
    parse_budget_deadlines,
    parse_opec_future_dates,
)
from services.runtime.store import RuntimeStateStore


ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests/fixtures/calendar"
NOW = datetime(2026, 10, 3, tzinfo=timezone.utc)
ENDPOINT_NOW = datetime(2026, 10, 4, tzinfo=timezone.utc)


def fixture(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def write_universe(path: Path) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "ticker",
                "company_name",
                "source_role",
                "historical_research_allowed",
                "current_dashboard_allowed",
            ],
        )
        writer.writeheader()
        writer.writerows(
            [
                {
                    "ticker": "ADBE",
                    "company_name": "ADOBE INC",
                    "source_role": "PROXY_QQQ_HOLDINGS",
                    "historical_research_allowed": "False",
                    "current_dashboard_allowed": "True",
                },
                {
                    "ticker": "OUT",
                    "company_name": "OUTSIDE",
                    "source_role": "TEST_EXCLUDED",
                    "historical_research_allowed": "False",
                    "current_dashboard_allowed": "False",
                },
                {
                    "ticker": "GOOG",
                    "company_name": "ALPHABET CLASS C",
                    "source_role": "PROXY_QQQ_HOLDINGS",
                    "historical_research_allowed": "False",
                    "current_dashboard_allowed": "True",
                },
                {
                    "ticker": "GOOGL",
                    "company_name": "ALPHABET CLASS A",
                    "source_role": "PROXY_QQQ_HOLDINGS",
                    "historical_research_allowed": "False",
                    "current_dashboard_allowed": "True",
                },
            ]
        )


def test_g17_feed_prose_shape_and_primary_fallback(tmp_path):
    rows = parse_g17(fixture("g17_feed.html"))
    future = [row for row in rows if row["scheduled_date"] >= "2026-10-04"]
    assert [row["scheduled_date"] for row in future] == [
        "2026-10-16",
        "2026-11-17",
        "2026-12-16",
    ]
    assert all(row["source_timezone"] == "America/New_York" for row in future)
    assert len({row["event_id"] for row in rows}) == len(rows)
    assert "2026-09-18" in {row["scheduled_date"] for row in rows}
    assert "2026-10-02" not in {row["scheduled_date"] for row in rows}
    assert parse_g17(fixture("g17_release_dates.html")) == []

    calls = []

    def fetcher(url):
        calls.append(url)
        return fixture(
            "g17_feed.html"
            if url == FED_G17_FEED_URL
            else "g17_release_dates.html"
        )

    status = refresh_source(
        "fed_g17",
        RuntimeStateStore(tmp_path),
        ENDPOINT_NOW,
        fetcher,
    )
    assert status["status"] == "VERIFIED_FUTURE_SCHEDULE"
    assert status["nearest_verified_future_event"].startswith("2026-10-16T09:15")
    assert status["source_url"] == FED_G17_FEED_URL
    assert calls == [
        "https://www.federalreserve.gov/releases/g17/release_dates.htm",
        FED_G17_FEED_URL,
    ]
    assert all(row["source_url"] == FED_G17_FEED_URL for row in status["events"])


def test_ism_live_semantic_text_shape_without_html_table():
    rows = parse_ism(fixture("ism_release_calendar.html"))
    future = {
        (row["event_subtype"], row["scheduled_date"], row["scheduled_at"])
        for row in rows
        if row["scheduled_date"] >= "2026-10-04"
    }
    assert future == {
        ("ISM_SERVICES", "2026-10-05", "2026-10-05T10:00:00-04:00"),
        ("ISM_MANUFACTURING", "2026-11-02", "2026-11-02T10:00:00-05:00"),
        ("ISM_SERVICES", "2026-11-04", "2026-11-04T10:00:00-05:00"),
        ("ISM_MANUFACTURING", "2026-12-01", "2026-12-01T10:00:00-05:00"),
        ("ISM_SERVICES", "2026-12-03", "2026-12-03T10:00:00-05:00"),
    }
    assert not any("FORECAST" in row["event_subtype"] for row in rows)


def test_ism_semantic_columns_preserve_published_shifted_days(tmp_path):
    status = refresh_source(
        "ism",
        RuntimeStateStore(tmp_path),
        NOW,
        lambda _: fixture("ism_release_calendar.html"),
    )
    assert status["status"] == "VERIFIED_FUTURE_SCHEDULE"
    observed = {(row["event_subtype"], row["scheduled_date"]) for row in status["events"]}
    assert observed == {
        ("ISM_SERVICES", "2026-10-05"),
        ("ISM_MANUFACTURING", "2026-11-02"),
        ("ISM_SERVICES", "2026-11-04"),
        ("ISM_MANUFACTURING", "2026-12-01"),
        ("ISM_SERVICES", "2026-12-03"),
    }
    assert all(row["source_timezone"] == "America/New_York" for row in status["events"])
    assert all(row["scheduled_at"] is not None for row in status["events"])
    assert not any("FORECAST" in row["event_subtype"] for row in status["events"])
    assert SOURCES["ism"][1] == ISM_REPORTS_URL


def test_ism_follows_only_official_calendar_link_and_never_synthesizes(tmp_path):
    landing = fixture("ism_reports_landing.html")
    linked = official_ism_schedule_urls(landing)
    assert linked == [ISM_RELEASE_CALENDAR_URL]
    calls = []

    def fetcher(url):
        calls.append(url)
        return fixture(
            "ism_release_calendar.html"
            if url == linked[0]
            else "ism_reports_landing.html"
        )

    status = refresh_source(
        "ism", RuntimeStateStore(tmp_path), ENDPOINT_NOW, fetcher
    )
    assert status["status"] == "VERIFIED_FUTURE_SCHEDULE"
    assert status["source_url"] == linked[0]
    assert calls == [ISM_REPORTS_URL, linked[0]]

    calls.clear()

    def direct_fallback_fetcher(url):
        calls.append(url)
        if url == ISM_RELEASE_CALENDAR_URL:
            return fixture("ism_release_calendar.html")
        return landing.replace(
            "/supply-management-news-and-reports/reports/rob-report-calendar/",
            "https://calendar.example.com/pmi-calendar",
        )

    direct = refresh_source(
        "ism",
        RuntimeStateStore(tmp_path / "direct"),
        ENDPOINT_NOW,
        direct_fallback_fetcher,
    )
    assert direct["status"] == "VERIFIED_FUTURE_SCHEDULE"
    assert direct["source_url"] == ISM_RELEASE_CALENDAR_URL
    assert calls == [ISM_REPORTS_URL, ISM_RELEASE_CALENDAR_URL]


def test_ism_captcha_uses_verified_snapshot_and_expires(tmp_path):
    captcha = """<html><body><form name="captcha_form" action="/captcha_resp">
    <input type="hidden" name="rtoken"></form>
    <script>grecaptcha.execute('site-key', {action: 'captcha_resp'})</script>
    </body></html>"""

    status = refresh_source(
        "ism",
        RuntimeStateStore(tmp_path),
        ENDPOINT_NOW,
        lambda _: captcha,
    )
    assert status["status"] == "VERIFIED_FUTURE_SCHEDULE"
    assert status["schedule_delivery_mode"] == "VERIFIED_OFFICIAL_SNAPSHOT_FALLBACK"
    assert status["live_access_status"] == "CAPTCHA_CHALLENGE"
    assert status["access_status"] == "ACCESS_BLOCKED_CAPTCHA_SNAPSHOT_FALLBACK"
    assert status["parser_status"] == "VERIFIED_SNAPSHOT_PARSED"
    assert status["error_state"] is None
    assert status["safe_error_reason"] is None
    assert status["source_url"] == ISM_RELEASE_CALENDAR_URL
    assert status["snapshot_verified_at"] == "2026-10-04"
    assert status["snapshot_valid_through"] == "2026-12-03"
    assert status["nearest_verified_future_event"].startswith("2026-10-05T10:00")
    assert {
        (row["event_subtype"], row["scheduled_date"])
        for row in status["events"]
    } == {
        ("ISM_SERVICES", "2026-10-05"),
        ("ISM_MANUFACTURING", "2026-11-02"),
        ("ISM_SERVICES", "2026-11-04"),
        ("ISM_MANUFACTURING", "2026-12-01"),
        ("ISM_SERVICES", "2026-12-03"),
    }
    assert all(
        row["source_role"] == "OFFICIAL_PUBLISHED_SCHEDULE_VERIFIED_SNAPSHOT"
        for row in status["events"]
    )

    expired = refresh_source(
        "ism",
        RuntimeStateStore(tmp_path / "expired"),
        datetime(2026, 12, 4, tzinfo=timezone.utc),
        lambda _: captcha,
    )
    assert expired["status"] == "SOURCE_ERROR"
    assert expired["safe_error_reason"] == "ISM_VERIFIED_SNAPSHOT_EXPIRED"


@pytest.mark.parametrize("code", [403, 404, 429])
def test_ism_blocked_http_uses_verified_snapshot(tmp_path, code):
    def blocked(url):
        raise HTTPError(url, code, "Blocked", hdrs=None, fp=None)

    status = refresh_source(
        "ism",
        RuntimeStateStore(tmp_path),
        ENDPOINT_NOW,
        blocked,
    )
    assert status["status"] == "VERIFIED_FUTURE_SCHEDULE"
    assert status["schedule_delivery_mode"] == "VERIFIED_OFFICIAL_SNAPSHOT_FALLBACK"
    assert status["live_access_status"] == f"HTTP_{code}"
    assert status["access_status"] == "ACCESS_FAILED_HTTP_SNAPSHOT_FALLBACK"
    assert status["parser_status"] == "VERIFIED_SNAPSHOT_PARSED"
    assert status["error_state"] is None
    assert status["safe_error_reason"] is None
    assert status["source_url"] == ISM_RELEASE_CALENDAR_URL
    assert status["future_event_count"] == 5
    assert status["nearest_verified_future_event"].startswith("2026-10-05T10:00")


def test_ism_unexpected_http_error_does_not_use_snapshot(tmp_path):
    def failed(url):
        raise HTTPError(url, 500, "Server Error", hdrs=None, fp=None)

    status = refresh_source(
        "ism",
        RuntimeStateStore(tmp_path),
        ENDPOINT_NOW,
        failed,
    )
    assert status["status"] == "SOURCE_ERROR"
    assert status["error_state"] == "HTTPError"
    assert status["safe_error_reason"] == "HTTP_500"
    assert status["events"] == []
    assert status.get("schedule_delivery_mode") is None


def test_ism_live_schedule_keeps_live_transport_metadata(tmp_path):
    body = fixture("ism_release_calendar.html")
    status = refresh_source(
        "ism",
        RuntimeStateStore(tmp_path),
        ENDPOINT_NOW,
        lambda _: body,
    )
    assert status["status"] == "VERIFIED_FUTURE_SCHEDULE"
    assert status["access_status"] == "ACCESS_OK"
    assert status["parser_status"] == "PARSED"
    assert status.get("schedule_delivery_mode") is None
    assert status.get("live_access_status") is None
    assert status["future_event_count"] == 5


def test_earnings_uses_current_universe_sessions_and_share_class_ids(tmp_path):
    universe = tmp_path / "universe.csv"
    write_universe(universe)
    rows = parse_earnings(
        {
            "earningsCalendar": [
                {"symbol": "ADBE", "date": "2026-10-20", "hour": "bmo"},
                {"symbol": "OUT", "date": "2026-10-20", "hour": "amc"},
                {"symbol": "GOOG", "date": "2026-10-21", "hour": "amc"},
                {"symbol": "GOOGL", "date": "2026-10-21", "hour": "dmh"},
                {"symbol": "ADBE", "date": "2026-10-20"},
            ]
        },
        universe,
    )
    assert {row["ticker"] for row in rows} == {"ADBE", "GOOG", "GOOGL"}
    assert {row["ticker"]: row["time_precision"] for row in rows} == {
        "ADBE": "BMO",
        "GOOG": "AMC",
        "GOOGL": "DURING_SESSION",
    }
    assert len(rows) == len({row["event_id"] for row in rows}) == 3
    assert all(row["event_subtype"] == "NDX_EARNINGS" for row in rows)
    assert all(row["universe_historical_research_allowed"] is False for row in rows)
    assert all(row["universe_source_role"] == "PROXY_QQQ_HOLDINGS" for row in rows)

    reversed_rows = parse_earnings(
        {
            "earningsCalendar": [
                {"symbol": "ADBE", "date": "2026-10-20"},
                {"symbol": "ADBE", "date": "2026-10-20", "hour": "bmo"},
            ]
        },
        universe,
    )
    assert len(reversed_rows) == 1
    assert reversed_rows[0]["time_precision"] == "BMO"


def test_earnings_time_unknown_and_missing_or_invalid_universe_fail_closed(tmp_path):
    universe = tmp_path / "universe.csv"
    write_universe(universe)
    row = parse_earnings(
        {"earningsCalendar": [{"symbol": "ADBE", "date": "2026-10-20"}]},
        universe,
    )[0]
    assert row["time_precision"] == "TIME_UNKNOWN" and row["scheduled_at"] is None
    with pytest.raises(ValueError, match="MISSING"):
        parse_earnings({"earningsCalendar": []}, tmp_path / "missing.csv")
    malformed = tmp_path / "malformed.csv"
    malformed.write_text("ticker,current_dashboard_allowed\nADBE,True\n", encoding="utf-8")
    with pytest.raises(ValueError, match="SCHEMA_INVALID"):
        load_current_earnings_universe(malformed)


def test_real_current_universe_is_current_only_proxy_metadata():
    universe, metadata = load_current_earnings_universe()
    assert len(universe) == metadata["universe_security_count"] == 100
    assert metadata["universe_source_role"] == "PROXY_QQQ_HOLDINGS"
    assert metadata["universe_historical_research_allowed"] is False
    assert metadata["universe_current_dashboard_allowed"] is True
    assert "ADBE" in universe


def test_earnings_refresh_exposes_coverage_metadata(tmp_path, monkeypatch):
    monkeypatch.setenv("FINNHUB_API_KEY", "fixture-key")
    payload = json.dumps(
        {
            "earningsCalendar": [
                {"symbol": "ADBE", "date": "2026-10-20", "hour": "amc"},
                {"symbol": "OUT", "date": "2026-10-20", "hour": "bmo"},
            ]
        }
    )
    status = refresh_source(
        "earnings", RuntimeStateStore(tmp_path), NOW, lambda *_: payload
    )
    assert status["status"] == "VERIFIED_FUTURE_SCHEDULE"
    assert status["universe_security_count"] == 100
    assert status["universe_source_role"] == "PROXY_QQQ_HOLDINGS"
    assert status["matched_earnings_security_count"] == 1
    assert status["future_earnings_event_count"] == 1

def test_bls_html_preserves_exact_eastern_times():
    from services.calendar.sources import BLS_YEARLY_SCHEDULE_URL
    assert BLS_YEARLY_SCHEDULE_URL == "https://www.bls.gov/schedule/{year}/home.htm"
    html = """
    <html><body>
    <p>NOTE: All times on calendar are Eastern Time.</p>
    <table>
      <tr><td>Wednesday, October 14, 2026</td><td>08:30 AM</td><td>Consumer Price Index for September 2026</td></tr>
      <tr><td>Thursday, October 15, 2026</td><td>08:30 AM</td><td>Producer Price Index for September 2026</td></tr>
      <tr><td>Friday, October 2, 2026</td><td>08:30 AM</td><td>Employment Situation for September 2026</td></tr>
    </table></body></html>
    """
    rows = parse_bls_schedule(html)
    by_subtype = {row["event_subtype"]: row for row in rows}
    assert by_subtype["CPIAUCSL"]["scheduled_at"].startswith("2026-10-14T08:30")
    assert by_subtype["CPILFESL"]["scheduled_at"].startswith("2026-10-14T08:30")
    assert by_subtype["PPIFIS"]["scheduled_at"].startswith("2026-10-15T08:30")
    assert by_subtype["PAYEMS"]["scheduled_at"].startswith("2026-10-02T08:30")
    assert by_subtype["UNRATE"]["scheduled_at"].startswith("2026-10-02T08:30")
    assert by_subtype["AVERAGE_HOURLY_EARNINGS"]["scheduled_at"].startswith(
        "2026-10-02T08:30"
    )
    assert all(row["source_timezone"] == "America/New_York" for row in rows)


def test_fec_general_election_source_url_is_current():
    from services.calendar.sources import SOURCES
    assert SOURCES["us_elections"][1] == (
        "https://www.fec.gov/introduction-campaign-finance/"
        "election-results-and-voting-information/"
    )


def test_fec_general_election_is_explicit_date_only():
    html = """
    <html><body><h2>Election dates</h2>
    <p>Tuesday, November 3, 2026, is the next regularly scheduled federal General Election date.</p>
    <p>Dates listed for scheduled future elections are tentative and subject to change.</p>
    </body></html>
    """
    rows = parse_fec_elections(html)
    assert len(rows) == 1
    row = rows[0]
    assert row["event_subtype"] == "US_ELECTION"
    assert row["scheduled_date"] == "2026-11-03"
    assert row["scheduled_at"] is None
    assert row["time_precision"] == "DATE_ONLY"


def test_ics_explicit_cancellation_is_preserved():
    text = """BEGIN:VCALENDAR
BEGIN:VEVENT
UID:bls-event-1
DTSTART;TZID=America/New_York:20261014T083000
SUMMARY:Consumer Price Index
STATUS:CANCELLED
END:VEVENT
END:VCALENDAR"""
    row = parse_ics(text, "bls")[0]
    assert row["status"] == "CANCELLED"
    assert row["source_identifier"] == "bls-event-1"
    assert row["scheduled_at"].startswith("2026-10-14T08:30")


def test_schedule_change_tracking_promotes_time_and_reschedule(tmp_path, monkeypatch):
    monkeypatch.setenv("FINNHUB_API_KEY", "fixture-key")
    store = RuntimeStateStore(tmp_path)
    first = json.dumps(
        {
            "earningsCalendar": [
                {
                    "symbol": "ADBE",
                    "date": "2026-10-20",
                    "year": 2026,
                    "quarter": 3,
                }
            ]
        }
    )
    second = json.dumps(
        {
            "earningsCalendar": [
                {
                    "symbol": "ADBE",
                    "date": "2026-10-21",
                    "hour": "amc",
                    "year": 2026,
                    "quarter": 3,
                }
            ]
        }
    )
    one = refresh_source("earnings", store, NOW, lambda *_: first)
    assert one["new_schedule_event_count"] == 1
    two = refresh_source("earnings", store, NOW, lambda *_: second)
    assert two["rescheduled_event_count"] == 1
    event = next(row for row in two["events"] if row["ticker"] == "ADBE")
    assert event["schedule_change"] == "RESCHEDULED"
    assert event["previous_scheduled_date"] == "2026-10-20"

    third = json.dumps(
        {
            "earningsCalendar": [
                {
                    "symbol": "ADBE",
                    "date": "2026-10-21",
                    "hour": "amc",
                    "year": 2026,
                    "quarter": 3,
                }
            ]
        }
    )
    # Re-seed a date-only record to verify session precision promotion separately.
    date_only_store = RuntimeStateStore(tmp_path / "date-only")
    refresh_source("earnings", date_only_store, NOW, lambda *_: first)
    promoted = json.dumps(
        {
            "earningsCalendar": [
                {
                    "symbol": "ADBE",
                    "date": "2026-10-20",
                    "hour": "amc",
                    "year": 2026,
                    "quarter": 3,
                }
            ]
        }
    )
    promoted_status = refresh_source(
        "earnings", date_only_store, NOW, lambda *_: promoted
    )
    promoted_event = next(
        row for row in promoted_status["events"] if row["ticker"] == "ADBE"
    )
    assert promoted_event["schedule_change"] == "TIME_CONFIRMED"
    assert promoted_status["time_confirmed_event_count"] == 1


def test_schedule_change_contract_time_status_postponed_and_disappearance():
    prior=[{"event_id":"x","source_id":"fed","event_subtype":"FOMC_MEETING","scheduled_date":"2026-11-01",
        "scheduled_at":"2026-11-01T14:00:00-05:00","status":"SCHEDULED"}]
    changed=[{"event_id":"x","source_id":"fed","event_subtype":"FOMC_MEETING","scheduled_date":"2026-11-01",
        "scheduled_at":"2026-11-01T15:00:00-05:00","status":"SCHEDULED"}]
    counts=_annotate_schedule_changes(prior,changed,"2026-10-04T00:00:00+00:00")
    assert changed[0]["schedule_change"]=="TIME_CHANGED"
    assert counts["time_changed_event_count"]==1

    postponed=[{**changed[0],"scheduled_at":"2026-11-01T14:00:00-05:00","status":"POSTPONED"}]
    counts=_annotate_schedule_changes(prior,postponed,"2026-10-04T00:00:00+00:00")
    assert postponed[0]["schedule_change"]=="STATUS_CHANGED"
    assert postponed[0]["status"]=="POSTPONED"
    assert counts["status_changed_event_count"]==1

    counts=_annotate_schedule_changes(prior,[],"2026-10-04T00:00:00+00:00")
    assert counts["removed_from_latest_source_count"]==1
    assert counts["cancelled_event_count"]==0

def test_official_issuer_ir_date_overrides_provider_conflict():
    html = """
    <html><body><article>
      <h2>Meta to Announce Third Quarter 2026 Results</h2>
      <p>October 10, 2026</p>
      <p>The company's third quarter 2026 financial results will be released
      after market close on Wednesday, October 28th, 2026.</p>
    </article></body></html>
    """
    official = [
        row
        for row in parse_issuer_earnings_ir(
            html,
            "META",
            "META PLATFORMS INC",
            "https://investor.atmeta.com/",
        )
        if row["scheduled_date"] >= "2026-10-04"
    ]
    assert len(official) == 1
    assert official[0]["scheduled_date"] == "2026-10-28"
    assert official[0]["time_precision"] == "AMC"
    assert official[0]["source_role"] == "OFFICIAL_ISSUER_PUBLISHED_SCHEDULE"
    assert official[0]["source"] == "META PLATFORMS INC 공식 IR"

    provider = [
        {
            **official[0],
            "scheduled_date": "2026-10-29",
            "source_role": "THIRD_PARTY_PROVIDER_PUBLISHED_SCHEDULE",
            "source_url": "https://finnhub.io/",
        }
    ]
    merged = merge_earnings_sources(provider, official)
    assert len(merged) == 1
    assert merged[0]["scheduled_date"] == "2026-10-28"
    assert merged[0]["source_role"] == "OFFICIAL_ISSUER_PUBLISHED_SCHEDULE"


def test_issuer_ir_announced_soon_never_synthesizes_date():
    html = """
    <html><body><section>
      <h3>When is the next earnings release?</h3>
      <p>First quarter earnings for fiscal year 2027 will be announced soon.</p>
    </section></body></html>
    """
    assert parse_issuer_earnings_ir(
        html,
        "MSFT",
        "MICROSOFT CORP",
        "https://www.microsoft.com/en-us/investor/",
    ) == []

def test_alpha_vantage_full_calendar_filters_to_current_universe(tmp_path):
    universe = tmp_path / "universe.csv"
    write_universe(universe)
    csv_payload = (
        "symbol,name,reportDate,fiscalDateEnding,estimate,currency\n"
        "ADBE,Adobe Inc,2026-10-20,2026-08-31,5.10,USD\n"
        "OUT,Outside Inc,2026-10-21,2026-09-30,1.00,USD\n"
    )
    rows = parse_alpha_vantage_earnings_csv(csv_payload, universe)
    assert len(rows) == 1
    assert rows[0]["ticker"] == "ADBE"
    assert rows[0]["scheduled_date"] == "2026-10-20"
    assert rows[0]["verification_status"] == "PROVIDER_ESTIMATED_SCHEDULE"
    assert rows[0]["schedule_confidence"] == "ESTIMATED"


def test_multi_provider_same_date_upgrades_estimated_confidence(tmp_path):
    universe = tmp_path / "universe.csv"
    write_universe(universe)
    alpha = parse_alpha_vantage_earnings_csv(
        "symbol,name,reportDate,fiscalDateEnding,estimate,currency\n"
        "ADBE,Adobe Inc,2026-10-20,2026-08-31,5.10,USD\n",
        universe,
    )
    finnhub = parse_earnings(
        {"earningsCalendar": [{"symbol": "ADBE", "date": "2026-10-20", "hour": "amc"}]},
        universe,
    )
    merged = merge_earnings_sources(finnhub + alpha, [])
    assert len(merged) == 1
    assert merged[0]["provider_agreement_count"] >= 2
    assert merged[0]["schedule_confidence"] == "MULTI_PROVIDER_ESTIMATE"


def test_election_snapshot_fallback_contract_exists():
    from services.calendar.future import US_ELECTION_VERIFIED_SNAPSHOT
    data = json.loads(US_ELECTION_VERIFIED_SNAPSHOT.read_text(encoding="utf-8"))
    assert data["scheduled_date"] == "2026-11-03"
    assert "fec.gov" in data["source_url"]

def test_major_issuer_tesla_uses_press_landing_page():
    from services.calendar.sources import MAJOR_ISSUER_IR
    assert MAJOR_ISSUER_IR["TSLA"][1] == "https://ir.tesla.com/press"


def test_calendar_ui_marks_provider_estimates():
    root = Path(__file__).resolve().parents[1]
    ui = (root / "terminal/components/calendar-workspace.tsx").read_text(encoding="utf-8")
    presentation = (root / "terminal/lib/presentation.ts").read_text(encoding="utf-8")
    assert '"예상 · "' in ui
    assert "공식 IR 확정 시 자동 승격" in ui
    assert 'PROVIDER_ESTIMATED_SCHEDULE: "공급자 예상 일정"' in presentation
    assert 'MULTI_PROVIDER_ESTIMATED_SCHEDULE: "복수 공급자 예상 일정"' in presentation



def test_ccep_trading_update_official_ir_exact_time():
    html = """
    <html><body><section>
      <div>03 Nov 2026</div>
      <h2>Q3 2026 Trading Update</h2>
      <p>Financial release: 7:00 GMT / 8:00 CET / 2 a.m. EST</p>
    </section></body></html>
    """
    rows = parse_issuer_earnings_ir(
        html,
        "CCEP",
        "COCA-COLA EUROPACIFIC PARTNERS",
        "https://ir.cocacolaep.com/financial-calendar",
    )
    assert len(rows) == 1
    assert rows[0]["scheduled_date"] == "2026-11-03"
    assert rows[0]["scheduled_at"].startswith("2026-11-03T02:00")
    assert rows[0]["source_role"] == "OFFICIAL_ISSUER_PUBLISHED_SCHEDULE"


def test_alphabet_share_classes_count_as_two_covered_securities():
    from services.calendar.future import _covered_earnings_symbols
    universe = {"GOOG": {}, "GOOGL": {}, "AAPL": {}}
    assert _covered_earnings_symbols({"ticker": "GOOG"}, universe) == {
        "GOOG",
        "GOOGL",
    }

def test_treasury_auction_parser_uses_explicit_table_dates():
    html = """
    <table>
      <tr><th>Security Type</th><th>Reopening</th><th>Announcement Date</th><th>Auction Date</th><th>Settlement Date</th></tr>
      <tr><td>10-Year NOTE</td><td>R</td><td>Thursday, October 01, 2026</td><td>Wednesday, October 07, 2026</td><td>Thursday, October 15, 2026</td></tr>
      <tr><td>20-Year BOND</td><td>R</td><td>Thursday, October 15, 2026</td><td>Wednesday, October 21, 2026</td><td>Friday, October 23, 2026</td></tr>
    </table>
    """
    rows = parse_treasury_auctions(html)
    assert [(row["security_type"], row["scheduled_date"]) for row in rows] == [
        ("10-YEAR NOTE", "2026-10-07"),
        ("20-YEAR BOND", "2026-10-21"),
    ]
    assert all(row["scheduled_at"] is None for row in rows)


def test_treasury_refunding_and_debt_limit_require_explicit_dates():
    refunding = parse_treasury_refunding(
        "<p>The next quarterly refunding announcement will take place on Wednesday, November 4, 2026.</p>"
    )
    assert refunding[0]["scheduled_date"] == "2026-11-04"
    debt = parse_treasury_debt_limit(
        "<p>Regarding the debt limit, Treasury expects cash and extraordinary measures to be exhausted by October 18, 2026.</p>"
    )
    assert debt[0]["scheduled_date"] == "2026-10-18"
    assert parse_treasury_debt_limit("<p>Debt limit uncertainty remains elevated.</p>") == []


def test_congress_floor_parser_preserves_explicit_time():
    html = "<p>Monday, October 5, 2026 Convene for a pro forma session at 4:00 p.m.</p>"
    rows = parse_congress_floor(html, "senate")
    assert len(rows) == 1
    assert rows[0]["event_subtype"] == "CONGRESSIONAL_SESSION"
    assert rows[0]["scheduled_at"].startswith("2026-10-05T16:00")


def test_budget_deadline_parser_only_uses_explicit_through_date():
    html = """
    <p>The Continuing Appropriations and Extensions Act, 2027 provides continuing
    appropriations to Federal agencies through December 11, 2026.</p>
    """
    rows = parse_budget_deadlines(html, "https://www.whitehouse.gov/example")
    assert len(rows) == 1
    assert rows[0]["event_subtype"] == "BUDGET_DEADLINE"
    assert rows[0]["scheduled_date"] == "2026-12-11"


def test_policy_detail_parsers_never_use_publication_date_alone():
    executive = """
    <article><p>September 29, 2026</p>
    <p>This Executive Order shall take effect on November 1, 2026.</p></article>
    """
    rows = parse_explicit_policy_dates(
        executive, "executive", "https://www.whitehouse.gov/presidential-actions/example"
    )
    assert len(rows) == 1
    assert rows[0]["scheduled_date"] == "2026-11-01"
    assert rows[0]["event_subtype"] == "EXECUTIVE_ORDER"
    assert parse_explicit_policy_dates(
        "<p>Executive Order published September 29, 2026.</p>",
        "executive",
        "https://www.whitehouse.gov/example",
    ) == []


def test_tariff_sanctions_and_geopolitical_future_dates_are_explicit():
    tariff = parse_explicit_policy_dates(
        "<p>Section 301 tariff action takes effect on November 15, 2026.</p>",
        "tariffs",
        "https://ustr.gov/example",
    )
    sanction = parse_explicit_policy_dates(
        "<p>OFAC sanctions General License expires on December 1, 2026.</p>",
        "sanctions",
        "https://ofac.treasury.gov/example",
    )
    geo = parse_explicit_policy_dates(
        "<p>The ceasefire will begin on October 20, 2026.</p>",
        "geopolitical",
        "https://press.un.org/example",
    )
    assert tariff[0]["event_subtype"] == "SECTION_301"
    assert sanction[0]["event_subtype"] == "SANCTIONS_EASING"
    assert geo[0]["event_subtype"] == "CEASEFIRE"


def test_opec_next_meeting_parser():
    rows = parse_opec_future_dates(
        "<p>The seven OPEC+ countries will continue to hold monthly meetings. The next meeting will be held on 4 October 2026.</p>",
        "https://www.opec.org/example",
    )
    assert len(rows) == 1
    assert rows[0]["scheduled_date"] == "2026-10-04"
    assert rows[0]["event_subtype"] == "OPEC_PLUS_MEETING"



def test_policy_announcement_uses_publisher_time_metadata():
    html = """
    <html><head><meta property="article:published_time" content="2026-10-04T15:00:00-04:00"></head>
    <body><h1>Executive Order on Semiconductor Supply Chains</h1></body></html>
    """
    rows = parse_official_policy_announcement(
        html,
        "executive",
        "https://www.whitehouse.gov/presidential-actions/2026/10/example/",
    )
    assert len(rows) == 1
    assert rows[0]["scheduled_date"] == "2026-10-04"
    assert rows[0]["stage"] == "ANNOUNCEMENT"


def test_policy_effective_date_preserves_exact_eastern_time_and_status():
    html = "<p>Section 301 tariff action will take effect at 12:01 a.m. ET on November 15, 2026.</p>"
    rows = parse_explicit_policy_dates(html, "tariffs", "https://ustr.gov/example")
    assert rows[0]["scheduled_at"].startswith("2026-11-15T00:01")
    assert rows[0]["status"] == "SCHEDULED"


def test_senate_abbreviated_month_floor_date():
    rows = parse_congress_floor(
        "<p>Monday, Oct 05, 2026 Convene for a pro forma session at 4:00 p.m.</p>",
        "senate",
    )
    assert len(rows) == 1
    assert rows[0]["scheduled_at"].startswith("2026-10-05T16:00")


def test_policy_watcher_empty_page_is_not_source_error(tmp_path):
    status = refresh_source(
        "executive",
        RuntimeStateStore(tmp_path),
        ENDPOINT_NOW,
        lambda _url: "<html><body><h1>Presidential Actions</h1><p>No future effective date listed.</p></body></html>",
    )
    assert status["status"] == "VERIFIED_NO_FUTURE_SCHEDULE"
    assert status["access_status"] == "ACCESS_OK"
    assert status["parser_status"] == "PARSED"
    assert status["future_event_count"] == 0
    assert status["verified_empty_schedule"] is True


def test_verified_empty_watcher_retains_prior_future_event(tmp_path):
    store = RuntimeStateStore(tmp_path)
    first = """
    <html><body><h1>Executive Order on Technology</h1>
    <p>This Executive Order shall take effect on November 1, 2026.</p></body></html>
    """
    one = refresh_source("executive", store, ENDPOINT_NOW, lambda _url: first)
    assert one["future_event_count"] == 1

    empty = """
    <html><body><h1>Presidential Actions</h1>
    <p>The listing page currently contains no explicit future effective date.</p></body></html>
    """
    two = refresh_source("executive", store, ENDPOINT_NOW, lambda _url: empty)
    assert two["status"] == "VERIFIED_FUTURE_SCHEDULE"
    assert two["future_event_count"] == 1
    assert two["retained_prior_future_event_count"] == 1
    assert two["events"][0]["schedule_retention_status"] == (
        "RETAINED_LAST_VERIFIED_NOT_IN_LATEST_SOURCE"
    )


def test_policy_detail_discovery_tolerates_www_alias():
    from services.calendar.sources import official_policy_detail_urls
    html = """
    <html><body>
      <a href="https://whitehouse.gov/presidential-actions/2026/10/example-executive-order/">
        Executive Order on Technology
      </a>
      <a href="https://example.com/presidential-actions/bad/">External</a>
    </body></html>
    """
    urls = official_policy_detail_urls(
        html,
        "https://www.whitehouse.gov/presidential-actions/",
        keywords=("executive order",),
    )
    assert urls == [
        "https://whitehouse.gov/presidential-actions/2026/10/example-executive-order/"
    ]


def test_verified_empty_source_is_operational_but_has_no_event_coverage():
    from services.calendar.future import taxonomy_coverage
    statuses = [
        {
            "source_id": "executive",
            "status": "VERIFIED_NO_FUTURE_SCHEDULE",
            "freshness_status": "CURRENT_SCHEDULED",
        }
    ]
    rows = taxonomy_coverage(statuses, [])
    executive = next(
        row for row in rows if row["event_subtype"] == "EXECUTIVE_EFFECTIVE"
    )
    assert executive["source_operational"] is True
    assert executive["verified_subtype_events_present"] is False
    assert executive["coverage_status"] == "COVERAGE_UNAVAILABLE"


def test_tesla_style_official_ir_keeps_webcast_clock_separate_from_release():
    html = """
    <html><body><article>
    <p>Tesla will release its financial results for the third quarter of 2026
    after market close on Wednesday, October 21, 2026.</p>
    <p>Management will hold a Q&A webcast at 5:30 p.m. ET.</p>
    </article></body></html>
    """
    rows = parse_issuer_earnings_ir(
        html, "TSLA", "TESLA INC", "https://ir.tesla.com/press"
    )
    assert len(rows) == 1
    row = rows[0]
    assert row["scheduled_date"] == "2026-10-21"
    assert row["scheduled_at"] is None
    assert row["time_precision"] == "AMC"
    assert row["conference_call_time_et"] == "17:30"
    assert row["source_role"] == "OFFICIAL_ISSUER_PUBLISHED_SCHEDULE"


def test_earnings_official_ir_runs_without_optional_provider_keys(tmp_path, monkeypatch):
    monkeypatch.delenv("FINNHUB_API_KEY", raising=False)
    monkeypatch.delenv("ALPHAVANTAGE_API_KEY", raising=False)
    monkeypatch.setattr(
        "services.calendar.future.MAJOR_ISSUER_IR",
        {"TSLA": ("TESLA INC", "https://ir.tesla.com/press")},
    )
    html = """
    <html><body><article>
    Tesla will release its financial results for the third quarter of 2026
    after market close on Wednesday, October 21, 2026.
    Management will hold a Q&A webcast at 5:30 p.m. ET.
    </article></body></html>
    """
    status = refresh_source(
        "earnings",
        RuntimeStateStore(tmp_path),
        ENDPOINT_NOW,
        lambda *_args, **_kwargs: html,
    )
    assert status["configured"] is True
    assert status["official_ir_collection_enabled"] is True
    assert status["finnhub_configured"] is False
    assert status["alpha_vantage_configured"] is False
    assert status["status"] == "VERIFIED_FUTURE_SCHEDULE"
    tesla = next(row for row in status["events"] if row.get("ticker") == "TSLA")
    assert tesla["scheduled_date"] == "2026-10-21"
    assert tesla["time_precision"] == "AMC"
    assert tesla["scheduled_at"] is None
    assert tesla["conference_call_time_et"] == "17:30"


def test_earnings_announced_soon_never_synthesizes_date():
    html = """
    <html><body><section>
    The date for Microsoft fiscal year 2027 first quarter earnings will be announced soon.
    </section></body></html>
    """
    assert parse_issuer_earnings_ir(
        html, "MSFT", "MICROSOFT CORP", "https://www.microsoft.com/en-us/investor/"
    ) == []
