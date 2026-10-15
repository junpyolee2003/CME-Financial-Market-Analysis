"""Read-only, offline Stage-1 time-label diagnostics and strict release gating."""
from datetime import datetime, timedelta
import json
import sqlite3

from services.trading import ls_mnq_history as history
from services.trading.ls_mnq_time_gate import (
    _regular_week_minute,
    _template_match,
    temporal_gate,
    main,
)


def _row(day, hhmmss, price="30000", volume="10"):
    return {
        "date": day, "time": hhmmss, "open": price,
        "high": "30000.25", "low": "29999.75", "close": price,
        "volume": volume,
    }


def test_wall_clock_start_end_hypotheses_disagree_at_boundaries():
    # Tuesday CME regular session: [17:00, next-day 16:00) Chicago wall time.
    tue_close = datetime(2026, 9, 15, 16, 0)
    tue_reopen_close = datetime(2026, 9, 15, 17, 1)
    assert _template_match(tue_close, "BAR_CLOSE_LABEL") is True
    assert _template_match(tue_close, "BAR_START_LABEL") is False
    assert _template_match(tue_reopen_close, "BAR_CLOSE_LABEL") is True
    assert _template_match(tue_reopen_close, "BAR_START_LABEL") is True
    assert _template_match(datetime(2026, 9, 15, 17, 0), "BAR_CLOSE_LABEL") is False
    assert _regular_week_minute(datetime(2026, 9, 19, 9, 0)) is False


def test_time_gate_favors_close_but_never_confirms_timezone_or_utc(tmp_path, capsys):
    archive = history.StagingArchive(tmp_path / "staged.sqlite3")
    archive.append_page("MNQZ26", history.normalize_rows(
        [_row("20260908", "160000"), _row("20260908", "170100"),
         _row("20260915", "160000"), _row("20260915", "170100")]),
        None, "2026-10-15T06:00:00+00:00")
    original_bytes = archive.path.read_bytes()
    report = temporal_gate(archive.path)
    template = report["regular_chicago_time_template_assumption_only"]
    assert report["observed_original_bars"] == 4
    assert report["pre_reference_bars"] == 2
    assert report["post_reference_bars"] == 2
    assert template["clock_basis_candidates"]["BAR_CLOSE_LABEL"]["outside_template"] == 0
    assert template["clock_basis_candidates"]["BAR_START_LABEL"]["outside_template"] == 1
    assert template["relative_best_fit"] == "BAR_CLOSE_PATTERN_FAVORED_NOT_VERIFIED"
    assert report["post_reference_label_boundary_examples"]["16:00"] == 1
    assert report["post_reference_label_boundary_examples"]["17:01"] == 1
    assert report["research_ready"] is False
    assert report["timestamp_timezone_verified"] is False
    assert report["bar_close_semantics_verified"] is False
    assert report["utc_bars_emitted"] == 0
    assert report["training_dataset_exported"] is False
    assert report["execution_permitted"] is False
    assert original_bytes == archive.path.read_bytes()
    assert main(["--path", str(archive.path)]) == 0
    cli = json.loads(capsys.readouterr().out)
    assert cli["status"] == "STAGE1_RESEARCH_DATASET_NOT_APPROVED"


def test_quarantined_revision_excluded_from_clock_comparison(tmp_path):
    archive = history.StagingArchive(tmp_path / "rev.sqlite3")
    row = history.normalize_rows([_row("20260915", "160000")])
    archive.append_page("MNQZ26", row, None, "2026-10-15T06:00:00+00:00")
    changed = history.normalize_rows([_row("20260915", "160000", price="30000.25")])
    archive.append_page("MNQZ26", changed, None, "2026-10-15T06:01:00+00:00")
    report = temporal_gate(archive.path)
    assert report["post_reference_bars"] == 1
    assert report["post_reference_unconflicted_bars_checked"] == 0
    assert report["quarantined_conflicted_timestamps"] == 1
    assert "UNRESOLVED_REVISION_TIMESTAMPS_EXCLUDE_FROM_TRAINING" in report[
        "research_release_blockers"]
    assert report["research_ready"] is False


def test_complete_sized_local_day_not_a_verified_session(tmp_path):
    archive = history.StagingArchive(tmp_path / "day.sqlite3")
    # 00:00 .. 16:00 (961) plus 17:01 .. 23:59 (419) = 1380
    day = "20260915"
    stamps = []
    for start, stop in (("000000", "160000"), ("170100", "235900")):
        current = datetime.strptime(day + start, "%Y%m%d%H%M%S")
        last = datetime.strptime(day + stop, "%Y%m%d%H%M%S")
        while current <= last:
            stamps.append(_row(day, current.strftime("%H%M%S")))
            current += timedelta(minutes=1)
    assert len(stamps) == 1380
    for offset in range(0, len(stamps), 180):
        archive.append_page("MNQZ26", history.normalize_rows(stamps[offset:offset+180]),
                            None, f"2026-10-15T06:{offset//180:02}:00+00:00")
    report = temporal_gate(archive.path)
    assert report["post_reference_1380_bar_local_dates"] == 1
    assert report["post_reference_daily_1380_is_not_a_verified_session"] is True
    assert report["regular_chicago_time_template_assumption_only"][
        "clock_basis_candidates"]["BAR_CLOSE_LABEL"]["outside_template"] == 0
    assert report["session_calendar_verified"] is False
    assert report["research_ready"] is False


def test_invalid_staging_cannot_become_research_ready(tmp_path):
    archive = history.StagingArchive(tmp_path / "corrupt.sqlite3")
    archive.append_page("MNQZ26", history.normalize_rows([_row("20260915", "160000")]),
                        None, "2026-10-15T06:00:00+00:00")
    with sqlite3.connect(archive.path) as db:
        db.execute("UPDATE raw_bars SET h='29999' WHERE contract='MNQZ26'")
    report = temporal_gate(archive.path)
    assert "ORIGINAL_OR_REVISION_STRUCTURAL_INTEGRITY_FAILED" in report[
        "research_release_blockers"]
    assert report["original_ohlcv_valid"] is False
    assert report["research_ready"] is False
    assert report["execution_permitted"] is False


def test_empty_archive_is_never_approved(tmp_path):
    archive = history.StagingArchive(tmp_path / "empty.sqlite3")
    report = temporal_gate(archive.path)
    assert report["observed_original_bars"] == 0
    assert report["research_ready"] is False
    assert report["status"] == "STAGE1_RESEARCH_DATASET_NOT_APPROVED"
