"""Fail-closed staged MNQ candidate exporter test with no broker calls."""
import csv
import hashlib
import json
import sqlite3

import pytest

from services.trading.ls_mnq_history import StagingArchive, normalize_rows
from services.trading.ls_mnq_dataset_release import build_candidate, main


def _row(clock,day="20260922",price="30000"):
    return {"date":day,"time":clock,"open":price,
            "high":"30000.25","low":"29999.75","close":price,
            "volume":"10"}


def test_candidate_excludes_gap_neighbors_conflicts_and_pre_roll(tmp_path,capsys):
    path=tmp_path/"history.sqlite3"
    db=StagingArchive(path)
    db.append_page("MNQZ26",normalize_rows([
        _row("155900","20260911"),
        _row("092100"),_row("092200"),_row("092400"),
        _row("092500"),_row("092600"),_row("092700")]),
        None,"2026-10-15T01:00:00Z")
    # Overwrite attempt becomes quarantined revision; original stays intact.
    db.append_page("MNQZ26",normalize_rows([
        _row("092600",price="30000.25")]),None,"2026-10-15T01:01:00Z")
    baseline=path.read_bytes()
    result=build_candidate(path,tmp_path/"candidate")
    assert result["research_ready"] is False
    assert result["execution_permitted"] is False
    assert result["source_original_rows"]==7
    assert result["candidate_1m_rows"]==3
    assert result["excluded_rows"]==4
    assert result["conflicted_timestamps"]==1
    assert result["unresolved_open_minute_absent_candles"]==1
    assert result["exclusion_counts_overlapping"]["CONFLICTING_BAR_REVISION"]==1
    assert result["exclusion_counts_overlapping"]["PRE_ROLL_THIN_CONTRACT"]==1
    assert result["exclusion_counts_overlapping"]["BEFORE_UNRESOLVED_OPEN_MINUTE_GAP"]==1
    assert result["exclusion_counts_overlapping"]["AFTER_UNRESOLVED_OPEN_MINUTE_GAP"]==1
    assert path.read_bytes()==baseline
    csv_path=tmp_path/"candidate"/"MNQZ26_1m_conditional_candidate.csv"
    rows=list(csv.DictReader(csv_path.open(encoding="utf-8")))
    assert len(rows)==3
    assert all(r["research_approved"]=="false" for r in rows)
    assert all(r["utc_close_candidate"].endswith("+00:00") for r in rows)
    assert result["candidate_sha256"]==hashlib.sha256(csv_path.read_bytes()).hexdigest()
    assert main(["--path",str(path),"--output-dir",str(tmp_path/"candidate")])==0
    assert json.loads(capsys.readouterr().out)["research_ready"] is False


def test_empty_and_corrupted_archive_fail_closed(tmp_path):
    path=tmp_path/"empty.sqlite3"
    StagingArchive(path)
    with pytest.raises(ValueError,match="EMPTY_STAGING"):
        build_candidate(path,tmp_path/"o")
    path2=tmp_path/"corrupt.sqlite3"
    db=StagingArchive(path2)
    db.append_page("MNQZ26",normalize_rows([_row("093000")]),
                   None,"2026-10-15T01:00:00Z")
    with sqlite3.connect(path2) as conn:
        conn.execute("UPDATE raw_bars SET h='29999' WHERE local_time='093000'")
    with pytest.raises(ValueError,match="STAGING_INTEGRITY_FAILED"):
        build_candidate(path2,tmp_path/"other")


def test_stage1_candidate_has_no_auto_training_release(tmp_path):
    db=StagingArchive(tmp_path/"source.sqlite3")
    db.append_page("MNQZ26",normalize_rows([
        _row("093000"),_row("093100"),_row("093200")]),
        None,"2026-10-15T01:00:00Z")
    got=build_candidate(db.path,tmp_path/"candidate")
    manifest=json.loads((tmp_path/"candidate"/
                         "MNQZ26_stage1_release_manifest.json").read_text())
    assert got["candidate_1m_rows"]==3
    assert manifest["PIT_macro_join_verified"] is False
    assert manifest["actual_MNQ_strategy_backtest_authorized"] is False
    assert manifest["user_explicit_release_approval"] is False
    assert manifest["contract_roll_history_verified"] is False
