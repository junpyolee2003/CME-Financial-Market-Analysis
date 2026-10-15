"""One-pass Stage1 closeout: 2026 Labor Day, underfilled minutes, safe DEMO only."""
from datetime import datetime, timezone
import json

import httpx

from services.trading import ls_mnq_history as h
from services.trading.ls_mnq_final_gate import (
    audit_calendar, close_stage1, candidate_open_minute, readonly_clock_probe,
    main,
)


def _bar(day, clock):
    return {"date": day, "time": clock, "open": "30000", "high": "30000.25",
            "low": "29999.75", "close": "30000", "volume": "1"}


def test_labor_day_ct_reference_1200_close_and_1701_close():
    assert candidate_open_minute(datetime(2026, 9, 7, 12, 0)) is True
    assert candidate_open_minute(datetime(2026, 9, 7, 12, 1)) is False
    assert candidate_open_minute(datetime(2026, 9, 7, 16, 59)) is False
    assert candidate_open_minute(datetime(2026, 9, 7, 17, 0)) is False
    assert candidate_open_minute(datetime(2026, 9, 7, 17, 1)) is True
    assert candidate_open_minute(datetime(2026, 9, 7, 17, 2)) is True
    assert candidate_open_minute(datetime(2026, 9, 8, 16, 0)) is True
    assert candidate_open_minute(datetime(2026, 9, 8, 16, 1)) is False


def test_holiday_pause_exactly_300_nontrade_minutes_not_missing_prices(tmp_path, capsys):
    archive = h.StagingArchive(tmp_path / "holiday.sqlite3")
    archive.append_page("MNQZ26", h.normalize_rows([
        _bar("20260907", "115900"), _bar("20260907", "120000"),
        _bar("20260907", "170100"), _bar("20260907", "170200")]),
        None, "2026-10-15T07:00:00+00:00")
    prior = archive.path.read_bytes()
    report = audit_calendar(archive.path)
    assert report["observed_labels_checked"] == 4
    assert report["observed_labels_outside_known_weekly_plus_labor_day_CT_hypothesis"] == 0
    assert report["labor_day_2026"]["holiday_halt_match_assuming_CT_close_labels"] is True
    assert report["labor_day_2026"]["observed_inside_12_01_through_17_00"] == 0
    assert report["gap_event_classification_under_CT_close_label_hypothesis"][
        "EXPLAINED_BY_CLOSED_TIME_CT_HYPOTHESIS"] == 1
    assert report["total_closed_minutes_between_bars"] == 300
    assert report["total_candidate_open_minutes_without_bar"] == 0
    result = close_stage1(archive.path)
    assert result["gate_6_calendar_hypothesis_checked"] is True
    assert result["gate_7_dataset_research_approval"] == "NOT_APPROVED"
    assert result["research_ready"] is False
    assert result["execution_permitted"] is False
    assert result["UTC_training_bars_exported"] == 0
    assert archive.path.read_bytes() == prior
    assert main(["--path", str(archive.path)]) == 0
    assert json.loads(capsys.readouterr().out)["status"] == (
        "STAGE1_AUDIT_COMPLETED_RESEARCH_RELEASE_BLOCKED")


def test_intraday_absent_trade_minute_stays_ambiguously_unfilled(tmp_path):
    archive = h.StagingArchive(tmp_path / "sparse.sqlite3")
    archive.append_page("MNQZ26", h.normalize_rows([
        _bar("20260915", "093000"), _bar("20260915", "093300")]),
        None, "2026-10-15T07:00:00+00:00")
    report = audit_calendar(archive.path)
    assert report["total_candidate_open_minutes_without_bar"] == 2
    assert report["total_closed_minutes_between_bars"] == 0
    assert report["candidate_open_minutes_are_not_confirmed_missing_trades"]
    assert report["candidate_open_minutes_without_observed_bar_by_roll"]["FROM_ROLL"] == 2
    assert close_stage1(archive.path)["research_ready"] is False


def test_nontrading_observation_is_counted_not_silently_discarded(tmp_path):
    archive = h.StagingArchive(tmp_path / "outside.sqlite3")
    archive.append_page("MNQZ26", h.normalize_rows([
        _bar("20260915", "160100"), _bar("20260915", "160200"),
        _bar("20260915", "160300")]),
        None, "2026-10-15T07:00:00+00:00")
    report = audit_calendar(archive.path)
    assert report["observed_labels_outside_known_weekly_plus_labor_day_CT_hypothesis"] == 3
    assert "OBSERVED_LABELS_OUTSIDE_KNOWN_CT_HOURS_NEED_MANUAL_REVIEW" in (
        close_stage1(archive.path)["research_release_blockers"])


def test_optional_probe_calls_only_readonly_whitelist_and_does_not_log_prices():
    requests = []
    def responder(req):
        tr = req.headers.get("tr_cd")
        requests.append((str(req.url), tr))
        assert "/order" not in str(req.url) and "/accno" not in str(req.url)
        if "oauth" in str(req.url):
            return httpx.Response(200, json={"access_token": "SECRET_BEARER"})
        if tr == "o3103":
            return httpx.Response(200, headers={"tr_cont": "N"}, json={
                "rsp_cd": "00000",
                "o3103OutBlock": {"shcode": "MNQZ26", "cts_date": "",
                                  "cts_time": "", "timediff": "-14"},
                "o3103OutBlock1": [_bar("20261015", "023000")]})
        if tr == "o3105":
            return httpx.Response(200, json={
                "rsp_cd": "00000",
                "o3105OutBlock": {
                    "Symbol": "MNQZ26", "OvsDate": "20261015", "TrdTm": "023000",
                    "KorDate": "20261015", "RcvTm": "163000", "TrdP": "30000.00"}})
        raise AssertionError("UNAUTHORIZED_TR")
    pauses = []
    with httpx.Client(transport=httpx.MockTransport(responder)) as client:
        result = readonly_clock_probe(
            client=client,
            credentials=lambda: ("DEMO_KEY", "DEMO_SECRET"),
            sleep=pauses.append,
            now=lambda: datetime(2026, 10, 15, 7, 31, tzinfo=timezone.utc))
    assert [tr for _, tr in requests] == [None, "o3103", "o3105"]
    assert result["only_requested_trs"] == ["o3103", "o3105"]
    assert result["orders_or_account_requests_sent"] == 0
    assert result["LS_IANA_time_basis_independently_verified"] is False
    assert result["LS_bar_start_or_close_independently_verified"] is False
    assert result["quote_status"] == "READ_ONLY_QUOTE_RECEIVED"
    assert pauses == [1.1]
    assert "SECRET_BEARER" not in str(result)
    assert "DEMO_SECRET" not in str(result)
    assert "TrdP" not in str(result)


def test_unavailable_demo_broker_remains_stopped_without_order(tmp_path):
    archive = h.StagingArchive(tmp_path / "empty.sqlite3")
    empty = close_stage1(archive.path)
    assert empty["research_ready"] is False
    with httpx.Client(transport=httpx.MockTransport(lambda req: (_ for _ in ()).throw(
            AssertionError("NETWORK_DISALLOWED")))) as client:
        result = readonly_clock_probe(
            client=client, credentials=lambda: ("", ""))
    assert result["status"] == "STOPPED_SAFELY"
    assert result["orders_or_account_requests_sent"] == 0
