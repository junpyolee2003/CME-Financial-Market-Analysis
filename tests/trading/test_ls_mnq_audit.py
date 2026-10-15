"""Offline regression for MNQ deep backfill and local quality reports."""
from datetime import datetime, timedelta, timezone
import json
import sqlite3

import httpx
import pytest

from services.trading import ls_mnq_history as history
from services.trading.ls_mnq_audit import audit_archive, main as audit_main


def _bar(clock, close="30000"):
    return {"date": "20261015", "time": clock,
            "open": close, "high": "30000.25", "low": "29999.75",
            "close": close, "volume": "10"}


def _page(*clocks, cursor=("", ""), header_key="opaque", end=False):
    return httpx.Response(200, headers={
        "tr_cont": "N" if end else "Y", "tr_cont_key": header_key},
        json={"rsp_cd": "00000",
              "o3103OutBlock": {"shcode": "MNQZ26",
                                "cts_date": cursor[0], "cts_time": cursor[1],
                                "timediff": "-14"},
              "o3103OutBlock1": [_bar(t) for t in clocks]})


def _client(pages):
    calls = []
    iterator = iter(pages)
    def responder(request):
        calls.append(request)
        assert str(request.url) == history.CHART_URL
        assert request.headers["tr_cd"] == "o3103"
        assert "/order" not in str(request.url) and "/accno" not in str(request.url)
        return next(iterator)
    return httpx.Client(transport=httpx.MockTransport(responder)), calls


def test_page_limit_checkpoint_resume_without_refetch_and_preserves_origins(tmp_path):
    archive = history.StagingArchive(tmp_path / "safe.sqlite3")
    client, requests = _client([
        _page("020000", "020100", cursor=("20261015", "020000"),
              header_key="continue-1"),
        _page("015800", "015900", "020000",
              cursor=("20261015", "015800"), header_key="continue-2"),
    ])
    ticks = iter(datetime(2026, 10, 15, 3, i, tzinfo=timezone.utc) for i in (0, 1))
    with client:
        first = history.collect(client, "FAKE_TOKEN", "MNQZ26", archive, max_pages=1,
                                clock=lambda: next(ticks), sleep=lambda _: None)
        assert first["stop_reason"] == "PAGE_LIMIT_REACHED"
        assert first["backfill_checkpoint_state"] == "ACTIVE"
        assert first["history_depth_limit_verified"] is False
        second = history.collect(client, "FAKE_TOKEN", "MNQZ26", archive, max_pages=1,
                                 resume_backfill=True, clock=lambda: next(ticks),
                                 sleep=lambda _: None)
    assert second["collection_mode"] == "RESUMED_BACKFILL"
    assert second["new_rows"] == 2 and second["overlapping_rows"] == 1
    assert second["staged_unique_1m_bars"] == 4
    assert second["backfill_checkpoint_state"] == "ACTIVE"
    request = json.loads(requests[1].content)["o3103InBlock"]
    assert request["cts_date"] == "20261015"
    assert request["cts_time"] == "020000"
    assert requests[1].headers["tr_cont_key"] == "continue-1"
    assert requests[1].headers["tr_cont"] == "Y"
    report = audit_archive(archive.path)
    assert report["staged_unique_1m_bars"] == 4
    assert report["backfill_checkpoint_state"] == "ACTIVE"
    assert report["local_gap_events_unclassified"] == 0
    assert report["research_ready"] is False
    assert "continue-1" not in str(report)


def test_legacy_staging_not_guessed_for_resume(tmp_path):
    archive = history.StagingArchive(tmp_path / "legacy.sqlite3")
    archive.append_page("MNQZ26", history.normalize_rows([_bar("020000")]),
                        None, "2026-10-15T03:00:00+00:00")
    client, calls = _client([])
    with client, pytest.raises(history.HistoryError, match="NO_STORED_BACKFILL_CHECKPOINT"):
        history.collect(client, "FAKE_TOKEN", "MNQZ26", archive,
                        resume_backfill=True, sleep=lambda _: None)
    assert not calls
    assert archive.summary("MNQZ26")["staged_unique_1m_bars"] == 1


def test_exhausted_checkpoint_does_not_restart_or_claim_depth(tmp_path):
    archive = history.StagingArchive(tmp_path / "complete.sqlite3")
    client, calls = _client([_page("020000", end=True)])
    with client:
        result = history.collect(client, "FAKE_TOKEN", "MNQZ26", archive,
                                 max_pages=10, sleep=lambda _: None)
        assert result["backfill_checkpoint_state"] == "EXHAUSTED"
        assert result["stop_reason"] == "NO_FURTHER_CURSOR_RETURNED"
        assert result["history_depth_limit_verified"] is False
        with pytest.raises(history.HistoryError, match="BACKFILL_CURSOR_EXHAUSTED"):
            history.collect(client, "FAKE_TOKEN", "MNQZ26", archive,
                            resume_backfill=True, sleep=lambda _: None)
    assert len(calls) == 1


def test_audit_gap_is_unclassified_and_read_only(tmp_path, monkeypatch, capsys):
    path = tmp_path / "gaps.sqlite3"
    archive = history.StagingArchive(path)
    archive.append_page("MNQZ26", history.normalize_rows(
        [_bar("010000"), _bar("010500"), _bar("011000")]),
        None, "2026-10-15T03:00:00+00:00")
    before = path.read_bytes()
    monkeypatch.setattr("services.trading.ls_mnq_audit.DEFAULT_ARCHIVE", path)
    assert audit_main([]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["same_local_date_gap_events_unclassified"] == 2
    assert report["largest_local_gap_minutes"] == 5
    assert report["local_gaps_are_not_verified_missing_bars"] is True
    assert report["timestamp_timezone_verified"] is False
    assert path.read_bytes() == before


def test_audit_detects_ohlcv_corruption_and_never_promotes(tmp_path):
    archive = history.StagingArchive(tmp_path / "tamper.sqlite3")
    archive.append_page("MNQZ26", history.normalize_rows([_bar("020000")]),
                        None, "2026-10-15T03:00:00+00:00")
    with sqlite3.connect(archive.path) as db:
        db.execute("UPDATE raw_bars SET h='29999' WHERE contract='MNQZ26'")
    report = audit_archive(archive.path)
    assert report["invalid_original_ohlcv"] == 1
    assert report["status"] == "STAGING_INTEGRITY_FAILURE"
    assert report["execution_permitted"] is False


def test_audit_revisions_remain_quarantined(tmp_path):
    archive = history.StagingArchive(tmp_path / "variants.sqlite3")
    archive.append_page("MNQZ26", history.normalize_rows([_bar("020000")]),
                        None, "2026-10-15T03:00:00+00:00")
    archive.append_page("MNQZ26", history.normalize_rows([_bar("020000", "30000.25")]),
                        None, "2026-10-15T03:00:01+00:00")
    report = audit_archive(archive.path)
    assert report["unresolved_conflicted_bars"] == 1
    assert report["quarantined_revision_variants"] == 1
    assert report["invalid_quarantined_revisions"] == 0
    assert report["revisions_quarantined_from_training"] is True
    assert report["research_ready"] is False


def test_refresh_from_latest_preserves_existing_deep_backfill_cursor(tmp_path):
    archive = history.StagingArchive(tmp_path / "progress.sqlite3")
    client, calls = _client([
        _page("020000", "020100", cursor=("20261015", "020000"), header_key="deep-key"),
        _page("030000", end=True),
    ])
    ticks = iter(datetime(2026, 10, 15, 4, i, tzinfo=timezone.utc) for i in (0, 1))
    with client:
        history.collect(client, "FAKE_TOKEN", "MNQZ26", archive,
                        max_pages=1, clock=lambda: next(ticks))
        original = archive.load_checkpoint("MNQZ26")
        refresh = history.collect(client, "FAKE_TOKEN", "MNQZ26", archive,
                                  max_pages=1, clock=lambda: next(ticks))
    assert refresh["collection_mode"] == "LATEST_FIRST"
    assert refresh["checkpoint_updated_this_run"] is False
    assert archive.load_checkpoint("MNQZ26") == original
    assert len(calls) == 2


def test_audit_rejects_corrupt_revision_field_provenance(tmp_path):
    archive = history.StagingArchive(tmp_path / "corrupt_revision.sqlite3")
    archive.append_page("MNQZ26", history.normalize_rows([_bar("020000")]),
                        None, "2026-10-15T03:00:00+00:00")
    archive.append_page("MNQZ26", history.normalize_rows([_bar("020000", "30000.25")]),
                        None, "2026-10-15T03:00:01+00:00")
    with sqlite3.connect(archive.path) as db:
        db.execute("UPDATE bar_revisions SET changed_fields='[\"volume\"]'")
    report = audit_archive(archive.path)
    assert report["invalid_quarantined_revisions"] == 1
    assert report["status"] == "STAGING_INTEGRITY_FAILURE"
    assert report["research_ready"] is False


def test_ct_session_patterns_remain_hypotheses_not_calendar_validation(tmp_path):
    archive = history.StagingArchive(tmp_path / "ct_hypothesis.sqlite3")
    observations = [
        {**_bar("160000"), "date": "20261015"},
        {**_bar("170100"), "date": "20261015"},
        {**_bar("160000"), "date": "20261016"},
        {**_bar("170100"), "date": "20261018"},
    ]
    archive.append_page("MNQZ26", history.normalize_rows(observations),
                        None, "2026-10-19T00:00:00+00:00")
    report = audit_archive(archive.path)
    hypothesis = report["ct_session_pattern_only_hypothesis"]
    assert hypothesis["maintenance_61m"] == 1
    assert hypothesis["weekend_2941m"] == 1
    assert hypothesis["assumed_iana_timezone"] == "America/Chicago"
    assert hypothesis["independently_verified"] is False
    assert report["unexplained_local_gap_events"] == 1
    assert report["gap_elapsed_minutes_histogram"]
    assert report["session_calendar_verified"] is False
    assert report["research_ready"] is False


def test_liquidity_roll_diagnostic_is_read_only_and_does_not_guess_missing_bars(tmp_path):
    archive = history.StagingArchive(tmp_path / "roll_diag.sqlite3")
    raw = [
        {**_bar("010000"), "date": "20260911", "volume": "3"},
        {**_bar("010200"), "date": "20260911", "volume": "5"},
        {**_bar("010000"), "date": "20260914", "volume": "20"},
        {**_bar("010100"), "date": "20260914", "volume": "40"},
        {**_bar("010400"), "date": "20260914", "volume": "50"},
    ]
    archive.append_page("MNQZ26", history.normalize_rows(raw),
                        None, "2026-10-15T06:00:00+00:00")
    before_bytes = archive.path.read_bytes()
    report = audit_archive(archive.path)
    profiles = report["liquidity_observation_by_roll_reference"]
    before = profiles["BEFORE_SEP14_ROLL_REFERENCE"]
    after = profiles["FROM_SEP14_ROLL_REFERENCE"]
    assert before["observed_bars"] == 2
    assert before["reported_volume_sum"] == 8
    assert before["short_same_date_gap_events_2_to_30m"] == 1
    assert after["observed_bars"] == 3
    assert after["reported_volume_sum"] == 110
    assert after["short_same_date_gap_events_2_to_30m"] == 1
    assert report["september_2026_equity_roll_reference"]["provider_local_timezone_verified"] is False
    assert [x["local_date"] for x in report["local_date_observations_near_september_roll"]] == [
        "20260911", "20260914"]
    assert report["daily_rows_are_not_full_session_completeness"] is True
    assert report["reported_volume_units_independently_verified"] is False
    assert report["research_ready"] is False
    assert report["execution_permitted"] is False
    assert archive.path.read_bytes() == before_bytes
