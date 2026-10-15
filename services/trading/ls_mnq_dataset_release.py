"""Offline Stage-1 MNQ clean-sample builder and fail-closed research-release check.

One command, one read-only scan of user-PC staging, with explicit exclusion
reasons and UTC *candidate* conversion. No secrets, broker requests, trades or
writes to the source SQLite. Outputs remain unapproved RESEARCH CANDIDATES.
"""
from __future__ import annotations

import argparse
import csv
from collections import Counter
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import sqlite3
from urllib.parse import quote
from zoneinfo import ZoneInfo

from .data import CONTRACT
from .ls_mnq_history import DEFAULT_ARCHIVE
from .ls_mnq_audit import audit_archive
from .ls_mnq_final_gate import candidate_open_minute, audit_calendar

ZONE = ZoneInfo("America/Chicago")
ROLL_BOUNDARY = "20260914"
# 2026-09-22 09:23 and 09:33 local were missing in real 54k staging.
# We flag BOTH neighboring observed candles to prohibit cross-gap returns.
# Detection also generalizes to other in-session gaps.
VALIDATION_LEVEL = "CONDITIONAL_CHICAGO_CLOSE_LABEL_NOT_PROVIDER_CERTIFIED"
COLUMNS = ("contract","local_close_label","utc_close_candidate","open","high",
           "low","close","volume","source","research_approved")


def _parse(day: str, clock: str):
    return datetime.strptime(day + clock, "%Y%m%d%H%M%S")


def _safe_utc_candidate(label: datetime):
    aware = label.replace(tzinfo=ZONE)
    utc = aware.astimezone(timezone.utc)
    if utc.astimezone(ZONE).replace(tzinfo=None) != label:
        raise ValueError("DST_NONEXISTENT_LOCAL_LABEL")
    # Ambiguous fold is not safely resolvable without source offset.
    if label.replace(tzinfo=ZONE, fold=0).utcoffset() != label.replace(
            tzinfo=ZONE, fold=1).utcoffset():
        raise ValueError("DST_AMBIGUOUS_LOCAL_LABEL")
    return utc.isoformat()


def build_candidate(path: Path = DEFAULT_ARCHIVE, output_dir: Path = Path(
        "data/runtime/competition2026/stage1_candidate"),
        contract: str = "MNQZ26") -> dict:
    """Emit candidate observations and a machine-readable manifest.

    Rows from post-roll contract alone (no invented front-month roll),
    excluding amended stamps, non-session stamps and both sides of any
    inside-session gap. The resulting dataset is NOT yet verified PIT,
    vendor time semantics or execution-ready; never auto-approve it.
    """
    if not CONTRACT.fullmatch(contract):
        raise ValueError("INVALID_HISTORY_CONTRACT")
    path = Path(path).resolve()
    output_dir = Path(output_dir).resolve()
    if output_dir == path.parent or path == output_dir or path.is_relative_to(output_dir):
        raise ValueError("OUTPUT_MUST_NOT_CONTAIN_SOURCE")
    qa = audit_archive(path, contract)
    calendar = audit_calendar(path, contract)
    if qa["invalid_original_ohlcv"] or qa["invalid_quarantined_revisions"]:
        raise ValueError("STAGING_INTEGRITY_FAILED")
    if calendar["observed_labels_outside_known_weekly_plus_labor_day_CT_hypothesis"]:
        raise ValueError("SESSION_TEMPLATE_MISMATCH")
    uri = "file:" + quote(path.as_posix(), safe="/:") + "?mode=ro"
    with sqlite3.connect(uri, uri=True, timeout=15) as db:
        conflicts = set(db.execute(
            "SELECT DISTINCT local_date,local_time FROM bar_revisions "
            "WHERE contract=? AND interval_minutes=1", (contract,)).fetchall())
        records = db.execute(
            "SELECT local_date,local_time,o,h,l,c,volume FROM raw_bars "
            "WHERE contract=? AND interval_minutes=1 ORDER BY local_date,local_time",
            (contract,)).fetchall()

    excluded = Counter()
    rows = []
    prev = None
    prev_index = None
    in_session_missing = 0
    in_session_gap_events = 0
    gap_details = []
    for day, clock, o, h, l, c, vol in records:
        stamp = _parse(day, clock)
        reasons = []
        if day < ROLL_BOUNDARY:
            reasons.append("PRE_ROLL_THIN_CONTRACT")
        if (day, clock) in conflicts:
            reasons.append("CONFLICTING_BAR_REVISION")
        if not candidate_open_minute(stamp):
            reasons.append("OUTSIDE_SESSION_TEMPLATE")
        if prev is not None and not (prev.strftime('%Y%m%d') < ROLL_BOUNDARY <= day):
            delta = int((stamp-prev).total_seconds()//60)
            if delta > 1:
                missing = [prev+timedelta(minutes=i) for i in range(1,delta)]
                open_missing = sum(candidate_open_minute(dt) for dt in missing)
                if open_missing:
                    in_session_missing += open_missing
                    in_session_gap_events += 1
                    if len(gap_details) < 20:
                        gap_details.append({
                            "previous_local_close":prev.strftime("%Y%m%d%H%M%S"),
                            "next_local_close":stamp.strftime("%Y%m%d%H%M%S"),
                            "open_minutes_without_bar":open_missing,
                        })
                    reasons.append("AFTER_UNRESOLVED_OPEN_MINUTE_GAP")
                    if prev_index is not None:
                        old = rows[prev_index]
                        old["reasons"].add("BEFORE_UNRESOLVED_OPEN_MINUTE_GAP")
        try:
            utc = _safe_utc_candidate(stamp)
        except ValueError:
            utc = None
            reasons.append("DST_LABEL_AMBIGUOUS_OR_NONEXISTENT")
        rows.append({
            "day":day, "clock":clock, "values":(o,h,l,c,vol),
            "utc":utc, "reasons":set(reasons),
        })
        prev = stamp
        prev_index = len(rows)-1

    # Reject artifact creation when source itself is absent or invalid.
    if not rows:
        raise ValueError("EMPTY_STAGING")
    for row in rows:
        for reason in row["reasons"]:
            excluded[reason] += 1
    clean = [r for r in rows if not r["reasons"]]
    if not clean:
        raise ValueError("NO_CLEAN_CANDIDATE_BARS")
    output_dir.mkdir(parents=True, exist_ok=True)
    csv_path = output_dir / (contract + "_1m_conditional_candidate.csv")
    manifest_path = output_dir / (contract + "_stage1_release_manifest.json")
    # Research consumers MUST check manifest; each row is also explicitly
    # marked unapproved so a CSV reader cannot silently treat it as ready.
    with csv_path.open("w", newline="", encoding="utf-8") as dest:
        writer = csv.writer(dest)
        writer.writerow(COLUMNS)
        for r in clean:
            writer.writerow((contract,r["day"]+r["clock"],r["utc"],
                             *r["values"],"LS_DEMO_O3103_STAGED","false"))
    checksum = hashlib.sha256(csv_path.read_bytes()).hexdigest()
    manifest = {
        "status":"CANDIDATE_EXPORTED_RESEARCH_RELEASE_NOT_APPROVED",
        "contract":contract,
        "source":"LS_DEMO_O3103_LOCAL_SQLITE_READ_ONLY",
        "source_original_rows":len(rows),
        "candidate_1m_rows":len(clean),
        "excluded_rows":len(rows)-len(clean),
        "exclusion_counts_overlapping":dict(sorted(excluded.items())),
        "unresolved_open_minute_gap_events":in_session_gap_events,
        "unresolved_open_minute_absent_candles":in_session_missing,
        "gap_examples":gap_details,
        "conflicted_timestamps":len(conflicts),
        "local_close_label_hypothesis":"America/Chicago",
        "timezone_conversion_evidence":VALIDATION_LEVEL,
        "cme_calendar_coverage":"REGULAR_PLUS_LABOR_DAY_2026_ONLY",
        "session_template_observed_outside":calendar[
            "observed_labels_outside_known_weekly_plus_labor_day_CT_hypothesis"],
        "candidate_date_min":clean[0]["day"],
        "candidate_date_max":clean[-1]["day"],
        "candidate_csv":str(csv_path),
        "candidate_sha256":checksum,
        "research_ready":False,
        "execution_permitted":False,
        "actual_MNQ_strategy_backtest_authorized":False,
        "PIT_macro_join_verified":False,
        "contract_roll_history_verified":False,
        "no_trade_policy_verified":False,
        "user_explicit_release_approval":False,
        "blocking_conditions":[
            "VENDOR_IANA_TIMEZONE_AND_BAR_LABEL_DEFINITION_NOT_FORMALLY_VERIFIED",
            "FULL_DATE_SPECIFIC_CME_CALENDAR_NOT_INDEPENDENTLY_ATTESTED",
            "UNKNOWN_NO_TRADE_EMISSION_POLICY_AND_RESIDUAL_GAPS",
            "POINT_IN_TIME_FEATURE_JOIN_AND_ROLL_PLAN_PENDING",
            "RELEASE_REQUIRES_USER_REVIEW_AND_APPROVAL",
        ],
    }
    manifest_path.write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+"\n",
                             encoding="utf-8")
    return manifest


def main(argv=None):
    ap=argparse.ArgumentParser(description="One-pass offline MNQ candidate builder; never approves training")
    ap.add_argument("--path",type=Path,default=DEFAULT_ARCHIVE)
    ap.add_argument("--output-dir",type=Path,default=Path(
        "data/runtime/competition2026/stage1_candidate"))
    ap.add_argument("--contract",default="MNQZ26")
    args=ap.parse_args(argv)
    try:
        result=build_candidate(args.path,args.output_dir,args.contract)
    except (ValueError,sqlite3.DatabaseError,OSError) as e:
        allow={"INVALID_HISTORY_CONTRACT","OUTPUT_MUST_NOT_CONTAIN_SOURCE",
               "STAGING_INTEGRITY_FAILED","SESSION_TEMPLATE_MISMATCH",
               "DST_NONEXISTENT_LOCAL_LABEL","DST_AMBIGUOUS_LOCAL_LABEL",
               "EMPTY_STAGING","NO_CLEAN_CANDIDATE_BARS",
               "STAGING_ARCHIVE_NOT_FOUND","STAGING_SCHEMA_INCOMPLETE"}
        code=str(e)
        result={"status":"STOPPED_SAFELY","reason":code if code in allow
                else "CANDIDATE_BUILD_FAILURE", "research_ready":False,
                "execution_permitted":False}
    print(json.dumps(result,ensure_ascii=False,indent=2))
    return 0 if result["status"]=="CANDIDATE_EXPORTED_RESEARCH_RELEASE_NOT_APPROVED" else 1


if __name__=="__main__":
    raise SystemExit(main())
