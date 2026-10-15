"""Credential-free LS o3103 historical backfill tests; MockTransport only."""
from datetime import datetime, timedelta, timezone
import json

import httpx
import pytest

from services.trading import ls_mnq_history as history


def _bar(day, clock, close="30000", volume="10"):
    return {"date": day, "time": clock, "open": close, "high": "30000.25",
            "low": "29999.75", "close": close, "volume": volume}


def _response(rows, *, cursor=("", ""), symbol="MNQZ26", cont="N"):
    return httpx.Response(200, headers={"tr_cont": cont},
                          json={"rsp_cd": "00000",
                                "o3103OutBlock": {"shcode": symbol,
                                                  "cts_date": cursor[0], "cts_time": cursor[1]},
                                "o3103OutBlock1": rows})


def _mock_client(responses):
    calls = []
    queue = iter(responses)
    def handler(req):
        calls.append(req)
        assert req.method == "POST"
        assert req.url == history.CHART_URL
        assert "/order" not in str(req.url) and "/accno" not in str(req.url)
        assert req.headers["tr_cd"] == "o3103"
        assert req.headers["authorization"] == "Bearer REDACTED_TEST_TOKEN"
        return next(queue)
    return httpx.Client(transport=httpx.MockTransport(handler)), calls


def test_o3103_body_cursor_and_header_continuation_with_overlap(tmp_path):
    first = _response([_bar("20261015", "030000"), _bar("20261015", "030100"),
                       _bar("20261015", "030200")],
                      cursor=("20261015", "030000"), cont="Y")
    second = _response([_bar("20261015", "025800"), _bar("20261015", "025900"),
                        _bar("20261015", "030000")])
    client, calls = _mock_client([first, second])
    clock = iter([datetime(2026, 10, 15, 3, 20, tzinfo=timezone.utc) + timedelta(microseconds=i)
                  for i in range(2)])
    pacing = []
    archive = history.StagingArchive(tmp_path / "ls.sqlite3")
    with client:
        result = history.collect(client, "REDACTED_TEST_TOKEN", "MNQZ26", archive,
                                 max_pages=5, sleep=pacing.append, clock=lambda: next(clock))
    assert result["pages_received"] == 2
    assert result["new_rows"] == 5 and result["overlapping_rows"] == 1
    assert result["staged_unique_1m_bars"] == 5
    assert result["stop_reason"] == "NO_FURTHER_CURSOR_RETURNED"
    assert result["research_ready"] is False and result["execution_permitted"] is False
    assert result["timestamp_timezone_verified"] is False
    assert pacing == [history.MIN_PACE_SECONDS]
    first_req = json.loads(calls[0].content)["o3103InBlock"]
    second_req = json.loads(calls[1].content)["o3103InBlock"]
    assert first_req == {"shcode": "MNQZ26", "ncnt": 1, "readcnt": 180,
                         "cts_date": "", "cts_time": ""}
    assert second_req["cts_date"] == "20261015" and second_req["cts_time"] == "030000"
    assert calls[0].headers["tr_cont"] == "N"
    assert calls[1].headers["tr_cont"] == "Y"
    assert "REDACTED_TEST_TOKEN" not in str(result)


def test_no_new_cursor_is_not_claimed_full_history(tmp_path):
    client, calls = _mock_client([_response([_bar("20261015", "030000")])])
    with client:
        result = history.collect(client, "REDACTED_TEST_TOKEN", "MNQZ26",
                                 history.StagingArchive(tmp_path / "b.sqlite3"), max_pages=20)
    assert len(calls) == 1
    assert result["history_depth_limit_verified"] is False
    assert result["stop_reason"] == "NO_FURTHER_CURSOR_RETURNED"


def test_repeat_cursor_stops_without_second_page_committing(tmp_path):
    cursor = ("20261015", "030000")
    archive = history.StagingArchive(tmp_path / "c.sqlite3")
    client, _ = _mock_client([
        _response([_bar("20261015", "030000")], cursor=cursor, cont="Y"),
        _response([_bar("20261015", "025900")], cursor=cursor, cont="Y"),
    ])
    with client, pytest.raises(history.HistoryError, match="REPEATED_HISTORY_CURSOR"):
        history.collect(client, "REDACTED_TEST_TOKEN", "MNQZ26", archive,
                        sleep=lambda _: None)
    assert archive.summary("MNQZ26")["staged_unique_1m_bars"] == 1


def test_forward_pagination_stops(tmp_path):
    archive = history.StagingArchive(tmp_path / "d.sqlite3")
    client, _ = _mock_client([
        _response([_bar("20261015", "030000")], cursor=("20261015", "030000"), cont="Y"),
        _response([_bar("20261015", "030100")]),
    ])
    with client, pytest.raises(history.HistoryError, match="HISTORY_CURSOR_NOT_MOVING_BACKWARD"):
        history.collect(client, "REDACTED_TEST_TOKEN", "MNQZ26", archive, sleep=lambda _: None)
    assert archive.summary("MNQZ26")["staged_unique_1m_bars"] == 1


def test_disallows_wrong_contract_and_unsafe_values():
    with pytest.raises(history.HistoryError, match="CHART_CONTRACT_MISMATCH"):
        history.parse_page(_response([], symbol="NQZ26").json(),
                           httpx.Headers(), "MNQZ26")
    with pytest.raises(history.HistoryError, match="MNQ_TICK_ALIGNMENT_FAILED"):
        history.normalize_rows([_bar("20261015", "030000", close="30000.13")])
    with pytest.raises(history.HistoryError, match="INVALID_EXCHANGE_LOCAL_CLOCK"):
        history.normalize_rows([_bar("20261099", "030000")])
    with pytest.raises(history.HistoryError, match="NON_MINUTE_EXCHANGE_CLOCK"):
        history.normalize_rows([_bar("20261015", "030059")])
    with pytest.raises(history.HistoryError, match="INVALID_CHART_NUMBER"):
        history.normalize_rows([_bar("20261015", "030000", volume="NaN")])
    with pytest.raises(history.HistoryError, match="INVALID_CHART_VOLUME"):
        history.normalize_rows([_bar("20261015", "030000", volume="2.5")])


def test_bad_response_no_raw_message_or_account_numbers():
    payload = {"rsp_cd": "99999", "rsp_msg": "secret-appkey 987654321", "account": "123"}
    with pytest.raises(history.HistoryError) as e:
        history.parse_page(payload, httpx.Headers(), "MNQZ26")
    assert str(e.value) == "BROKER_REJECTED_CHART"
    assert "secret" not in str(e.value)


def test_page_revision_quarantined_and_original_unchanged(tmp_path):
    db = history.StagingArchive(tmp_path / "e.sqlite3")
    stamp = "2026-10-15T03:12:00+00:00"
    old = _bar("20261015", "030000")
    db.append_page("MNQZ26", history.normalize_rows([old]), None, stamp)
    new = _bar("20261015", "025900")
    modified = _bar("20261015", "030000", close="30000.25")
    result = db.append_page("MNQZ26", history.normalize_rows([new, modified]), None,
                            "2026-10-15T03:13:00+00:00")
    assert result == {"new_rows": 1, "overlapping_rows": 0,
                      "quarantined_revision_observations": 1, "new_revision_variants": 1}
    summary = db.summary("MNQZ26")
    assert summary["staged_unique_1m_bars"] == 2
    assert summary["unresolved_conflicted_bars"] == 1
    assert summary["quarantined_revision_variants"] == 1
    assert summary["recent_revision_examples"] == [{
        "exchange_local": "20261015030000", "changed_fields": ["open", "close"],
        "observations": 1}]
    assert summary["research_ready"] is False
    import sqlite3
    with sqlite3.connect(db.path) as cx:
        row = cx.execute(
            "SELECT o,c FROM raw_bars WHERE contract='MNQZ26' AND local_time='030000'"
        ).fetchone()
        revised = cx.execute("SELECT o,c FROM bar_revisions WHERE local_time='030000'").fetchone()
    assert row == ("30000", "30000")
    assert revised == ("30000.25", "30000.25")


def test_revisions_repeat_increments_sightings_without_overwrite(tmp_path):
    db = history.StagingArchive(tmp_path / "repeat.sqlite3")
    old = history.normalize_rows([_bar("20261015", "030000")])
    revision = history.normalize_rows([_bar("20261015", "030000", close="30000.25")])
    db.append_page("MNQZ26", old, None, "2026-10-15T03:00:00+00:00")
    db.append_page("MNQZ26", revision, None, "2026-10-15T03:01:00+00:00")
    result = db.append_page("MNQZ26", revision, None, "2026-10-15T03:02:00+00:00")
    assert result["quarantined_revision_observations"] == 1
    assert result["new_revision_variants"] == 0
    summary = db.summary("MNQZ26")
    assert summary["quarantined_revision_variants"] == 1
    assert summary["quarantined_revision_observations_total"] == 2
    assert summary["unresolved_conflicted_bars"] == 1


def test_reformatted_same_price_not_classified_as_revision(tmp_path):
    db = history.StagingArchive(tmp_path / "repr.sqlite3")
    original = history.normalize_rows([_bar("20261015", "030000", close="30000")])
    duplicate = history.normalize_rows([_bar("20261015", "030000", close="30000.00")])
    db.append_page("MNQZ26", original, None, "2026-10-15T03:00:00+00:00")
    counts = db.append_page("MNQZ26", duplicate, None, "2026-10-15T03:01:00+00:00")
    assert counts["overlapping_rows"] == 1
    assert counts["quarantined_revision_observations"] == 0


def test_backfill_continues_across_quarantined_revision_and_paginates(tmp_path):
    db = history.StagingArchive(tmp_path / "continuing.sqlite3")
    stamp = "2026-10-15T03:12:00+00:00"
    db.append_page("MNQZ26", history.normalize_rows(
        [_bar("20261015", "030000"), _bar("20261015", "030100")]), None, stamp)
    client, calls = _mock_client([
        _response([_bar("20261015", "025900"),
                   _bar("20261015", "030000", close="30000.25"),
                   _bar("20261015", "030100")],
                  cursor=("20261015", "025900"), cont="Y"),
        _response([_bar("20261015", "025700"), _bar("20261015", "025800"),
                   _bar("20261015", "025900")])
    ])
    ticks = iter([datetime(2026, 10, 15, 3, 20, i, tzinfo=timezone.utc)
                  for i in (0, 1)])
    with client:
        result = history.collect(client, "REDACTED_TEST_TOKEN", "MNQZ26", db,
                                 max_pages=25, sleep=lambda _: None,
                                 clock=lambda: next(ticks))
    assert len(calls) == 2
    assert result["pages_received"] == 2
    assert result["new_rows"] == 3
    assert result["overlapping_rows"] == 2
    assert result["quarantined_revision_observations_this_run"] == 1
    assert result["new_revision_variants_this_run"] == 1
    assert result["status"] == "STAGED_WITH_QUARANTINED_REVISIONS"
    assert result["staged_unique_1m_bars"] == 5
    assert result["unresolved_conflicted_bars"] == 1
    assert result["stop_reason"] == "NO_FURTHER_CURSOR_RETURNED"
    assert result["research_ready"] is False and result["execution_permitted"] is False


def test_page_dedup_repeated_within_page_and_closed_boundary(tmp_path):
    rows = history.normalize_rows([_bar("20261015", "030000"),
                                   _bar("20261015", "030000")])
    assert len(rows) == 1
    db = history.StagingArchive(tmp_path / "f.sqlite3")
    assert db.append_page("MNQZ26", rows, None, "2026-10-15T03:30:00Z")["new_rows"] == 1


def test_rate_gate_contract_and_pagination_limits(tmp_path):
    archive = history.StagingArchive(tmp_path / "g.sqlite3")
    client, _ = _mock_client([])
    with client:
        for kwargs in ({"pace_seconds": 0.5}, {"max_pages": 0},
                       {"max_pages": 101}, {"readcnt": 181}):
            with pytest.raises(history.HistoryError):
                history.collect(client, "REDACTED_TEST_TOKEN", "MNQZ26",
                                archive, **kwargs)
        with pytest.raises(history.HistoryError):
            history.collect(client, "REDACTED_TEST_TOKEN", "NQZ26", archive)


def test_auth_and_fetch_use_demo_only_chart_whitelist():
    urls = []
    def handler(req):
        urls.append(str(req.url))
        if str(req.url) == history.TOKEN_URL:
            assert b"demo-key" in req.content and b"demo-secret" in req.content
            return httpx.Response(200, json={"access_token": "REDACTED_TEST_TOKEN"})
        return _response([_bar("20261015", "030000")])
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        token = history._oauth(client, "demo-key", "demo-secret")
        assert token == "REDACTED_TEST_TOKEN"
        history.fetch_page(client, token, "MNQZ26", None, "", 180)
    assert urls == [history.TOKEN_URL, history.CHART_URL]
    assert all("/order" not in url and "/accno" not in url for url in urls)


def test_header_y_without_body_cursor_is_rejected():
    with pytest.raises(history.HistoryError, match="CONTINUATION_CURSOR_REQUIRED"):
        history.parse_page(_response([_bar("20261015", "030000")]).json(),
                           httpx.Headers({"tr_cont": "Y"}), "MNQZ26")


def test_inspect_only_requires_no_credentials_or_network(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(history, "DEFAULT_ARCHIVE", tmp_path / "empty.sqlite3")
    monkeypatch.setattr(history, "read_demo_credentials", lambda: (_ for _ in ()).throw(AssertionError("unexpected")))
    assert history.main(["--inspect-only"]) == 0
    output = json.loads(capsys.readouterr().out)
    assert output["research_ready"] is False
    assert output["staged_unique_1m_bars"] == 0



def test_migrates_existing_old_database_without_losing_bars(tmp_path):
    import sqlite3
    p = tmp_path / "legacy.sqlite3"
    with sqlite3.connect(p) as db:
        db.execute("""CREATE TABLE raw_bars(contract TEXT NOT NULL,
                   interval_minutes INTEGER NOT NULL,local_date TEXT NOT NULL,local_time TEXT NOT NULL,
                   o TEXT NOT NULL,h TEXT NOT NULL,l TEXT NOT NULL,c TEXT NOT NULL,
                   volume TEXT NOT NULL,received_utc TEXT NOT NULL,
                   PRIMARY KEY(contract,interval_minutes,local_date,local_time))""")
        db.execute("""INSERT INTO raw_bars VALUES(?,?,?,?,?,?,?,?,?,?)""",
                   ("MNQZ26",1,"20261015","030000","30000.00","30000.25",
                    "29999.75","30000.00","10","2026-10-15T03:12:00+00:00"))
    archive=history.StagingArchive(p)
    before=archive.summary("MNQZ26")
    assert before["staged_unique_1m_bars"] == 1
    same=history.normalize_rows([_bar("20261015","030000",close="30000")])
    assert archive.append_page("MNQZ26",same,None,"2026-10-15T03:15:00+00:00")[
        "overlapping_rows"] == 1
    assert archive.summary("MNQZ26")["quarantined_revision_variants"] == 0


def test_conflicting_within_page_still_stops_without_staging(tmp_path):
    p=tmp_path/"corrupt.sqlite3"
    a=_bar("20261015","030000")
    b=_bar("20261015","030000",close="30000.25")
    with pytest.raises(history.HistoryError,match="CONFLICTING_WITHIN_PAGE_BAR"):
        history.normalize_rows([a,b])
    assert history.StagingArchive(p).summary("MNQZ26")["staged_unique_1m_bars"]==0


def test_revision_status_cli_is_not_error_but_remains_unapproved(tmp_path, monkeypatch, capsys):
    db=history.StagingArchive(tmp_path/"status.sqlite3")
    original=history.normalize_rows([_bar("20261015","030000")])
    variant=history.normalize_rows([_bar("20261015","030000",close="30000.25")])
    db.append_page("MNQZ26",original,None,"2026-10-15T03:20:00+00:00")
    db.append_page("MNQZ26",variant,None,"2026-10-15T03:21:00+00:00")
    monkeypatch.setattr(history,"DEFAULT_ARCHIVE",db.path)
    assert history.main(["--inspect-only"])==0
    result=json.loads(capsys.readouterr().out)
    assert result["unresolved_conflicted_bars"]==1
    assert result["revisions_quarantined_from_training"] is True



def test_page_cap_accepts_100_but_fails_closed_after_no_rows(tmp_path):
    client, calls = _mock_client([_response([])])
    with client:
        report = history.collect(client, "REDACTED_TEST_TOKEN", "MNQZ26",
                                 history.StagingArchive(tmp_path / "range.sqlite3"),
                                 max_pages=100, sleep=lambda _: None)
    assert len(calls) == 1
    assert report["stop_reason"] == "EMPTY_HISTORY_PAGE"
    assert report["staged_unique_1m_bars"] == 0
    assert report["history_depth_limit_verified"] is False
    assert report["research_ready"] is False
    assert report["execution_permitted"] is False


def test_provider_timediff_retained_but_not_promoted_to_utc(tmp_path):
    payload = _response([_bar("20261015", "030000")]).json()
    payload["o3103OutBlock"]["timediff"] = -14
    parsed = history.parse_page(payload, httpx.Headers(), "MNQZ26")
    assert parsed["provider_timediff"] == "-14"
    db = history.StagingArchive(tmp_path / "source.sqlite3")
    db.append_page("MNQZ26", parsed["rows"], None,
                   "2026-10-15T03:12:00+00:00", parsed["provider_timediff"])
    report = db.summary("MNQZ26")
    assert report["provider_timediff_values_uninterpreted"] == ["-14"]
    assert report["timestamp_timezone_verified"] is False
    assert report["bar_close_semantics_verified"] is False
    assert report["research_ready"] is False


@pytest.mark.parametrize("bad", ["NaN", "Infinity", "secret-not-a-number", 10000])
def test_rejects_invalid_timediff_without_raw_broker_data(bad):
    payload = _response([_bar("20261015", "030000")]).json()
    payload["o3103OutBlock"]["timediff"] = bad
    with pytest.raises(history.HistoryError, match="INVALID_PROVIDER_TIMEDIFF") as err:
        history.parse_page(payload, httpx.Headers(), "MNQZ26")
    assert str(bad) not in str(err.value)


def test_historical_staging_migration_adds_timediff_column_without_altering_first_seen(tmp_path):
    import sqlite3
    path = tmp_path / "old_schema.sqlite3"
    with sqlite3.connect(path) as db:
        db.execute("""CREATE TABLE retrieval_pages(
            contract TEXT NOT NULL, interval_minutes INTEGER NOT NULL,
            requested_at_utc TEXT NOT NULL, count INTEGER NOT NULL,
            earliest_local TEXT, latest_local TEXT, cursor_available INTEGER NOT NULL,
            PRIMARY KEY(contract,interval_minutes,requested_at_utc))""")
        db.execute("INSERT INTO retrieval_pages VALUES(?,?,?,?,?,?,?)",
                   ("MNQZ26", 1, "2026-10-15T02:00:00+00:00", 180,
                    "20261015000000", "20261015025900", 1))
    archive = history.StagingArchive(path)
    with sqlite3.connect(path) as db:
        cols = [r[1] for r in db.execute("PRAGMA table_info(retrieval_pages)")]
        old_count = db.execute(
            "SELECT COUNT(*) FROM retrieval_pages WHERE contract='MNQZ26'").fetchone()[0]
    assert "provider_timediff" in cols
    assert old_count == 1
    assert archive.summary("MNQZ26")["provider_timediff_values_uninterpreted"] == []
