"""One-run Stage-1 closeout: CME special hours + LS read-only clock evidence.

Never writes staging/UTC training bars, never requests account or order endpoints.
Regular hours and 2026-09-07 holiday are *calendar references*, not evidence
of LS o3103 minute-label semantics or the provider's timediff direction.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sqlite3
import time
from urllib.parse import quote
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import httpx

from .data import CONTRACT
from .ls_auth_probe import read_demo_credentials
from .ls_mnq_history import DEFAULT_ARCHIVE, HistoryError, _oauth, fetch_page
from .ls_mnq_time_gate import _regular_week_minute, temporal_gate
from .ls_mnq_quote_probe import MASTER_URL
from .ls_mnq_tick_crosscheck import readonly_tick_probe

# Equity-index Globex Labor Day holiday: 2026-09-07 12:00 CT halt,
# 17:00 CT resume (for the subsequent Sep-8 trade date).
# See CME official 2026 holiday calendar and product-specific confirmations.
HOLIDAY_DATE = "20260907"
HOLIDAY_SOURCE = "https://www.cmegroup.com/trading-hours.html"
EQUITY_HOLIDAY_HOURS_CORROBORATION = (
    "https://www.ironbeam.com/labor-day-trading-schedule-2026/"
)
ROLL_REFERENCE = "20260914"


def candidate_open_minute(label: datetime) -> bool:
    """Evaluate a naive *assumed Chicago close-label* minute against known hours.

    Includes ONLY the 2026 Sep-7 special equity index halt and regular weekly
    schedule; not a complete CME holiday/DST calendar.
    """
    start = label - timedelta(minutes=1)
    if not _regular_week_minute(start):
        return False
    if start.strftime("%Y%m%d") == HOLIDAY_DATE and 12 <= start.hour < 17:
        return False
    return True


def audit_calendar(path: Path, contract: str = "MNQZ26") -> dict:
    """Read-only per-minute comparison of observed labels/gaps to a CT hypothesis."""
    if not CONTRACT.fullmatch(contract):
        raise ValueError("INVALID_HISTORY_CONTRACT")
    path = Path(path)
    if not path.is_file():
        raise ValueError("STAGING_ARCHIVE_NOT_FOUND")
    uri = "file:" + quote(path.resolve().as_posix(), safe="/:") + "?mode=ro"
    total = 0
    outside = []
    outside_count = 0
    gap_types = Counter()
    gap_evidence = Counter()
    candidates = Counter()
    post_candidate_examples = []
    found_holiday = []
    prev = None
    try:
        with sqlite3.connect(uri, uri=True, timeout=15.0) as db:
            tables = {row[0] for row in db.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")}
            if "raw_bars" not in tables:
                raise ValueError("STAGING_SCHEMA_INCOMPLETE")
            for day, clock in db.execute(
                """SELECT local_date,local_time FROM raw_bars
                   WHERE contract=? AND interval_minutes=1
                   ORDER BY local_date,local_time""", (contract,)
            ):
                label = datetime.strptime(day + clock, "%Y%m%d%H%M%S")
                total += 1
                if not candidate_open_minute(label):
                    outside_count += 1
                    if len(outside) < 10:
                        outside.append(day + clock)
                if HOLIDAY_DATE == day and "115500" <= clock <= "170500":
                    found_holiday.append(clock)
                if prev is not None:
                    missing = int((label-prev).total_seconds()//60)-1
                    if missing > 0:
                        cursor = prev + timedelta(minutes=1)
                        in_session = out_session = 0
                        while cursor < label:
                            if candidate_open_minute(cursor):
                                in_session += 1
                            else:
                                out_session += 1
                            cursor += timedelta(minutes=1)
                        if in_session == 0:
                            gap_types["EXPLAINED_BY_CLOSED_TIME_CT_HYPOTHESIS"] += 1
                        elif out_session > 0:
                            gap_types["MIXED_CLOSED_AND_OPEN_CT_HYPOTHESIS"] += 1
                        else:
                            gap_types["WITHIN_OPEN_SESSION_CT_HYPOTHESIS"] += 1
                        key = "BEFORE_ROLL" if prev.strftime("%Y%m%d") < ROLL_REFERENCE else "FROM_ROLL"
                        candidates[key] += in_session
                        gap_evidence["closed_minutes_between_bars"] += out_session
                        gap_evidence["open_minutes_without_observed_bar"] += in_session
                        if (in_session > 0 and key == "FROM_ROLL"
                                and len(post_candidate_examples) < 10):
                            post_candidate_examples.append({
                                "from_provider_local": prev.strftime("%Y%m%d%H%M%S"),
                                "to_provider_local": label.strftime("%Y%m%d%H%M%S"),
                                "candidate_open_minutes": in_session,
                            })
                prev = label
    except (sqlite3.DatabaseError, ValueError) as exc:
        if isinstance(exc, ValueError) and str(exc) == "STAGING_SCHEMA_INCOMPLETE":
            raise
        raise ValueError("STAGING_CALENDAR_READ_FAILED") from exc

    # Specific observed 12:00 → 17:01 local-label gap proves no assumed
    # *open-session* minutes are missing during the documented holiday halt.
    h = set(found_holiday)
    holiday = {
        "provider_local_date": "2026-09-07",
        "official_cme_calendar": HOLIDAY_SOURCE,
        "published_equity_schedule_confirmation": EQUITY_HOLIDAY_HOURS_CORROBORATION,
        "observed_12_00": "120000" in h,
        "observed_17_00": "170000" in h,
        "observed_17_01": "170100" in h,
        "observed_inside_12_01_through_17_00": sum(
            "120000" < x <= "170000" for x in found_holiday
        ),
        "closed_minutes_in_published_halt": 300,
        "holiday_halt_match_assuming_CT_close_labels": (
            "120000" in h and "170100" in h
            and not any("120000" < x <= "170000" for x in found_holiday)
        ),
        "LS_provider_timezone_independently_verified": False,
    }
    return {
        "observed_labels_checked": total,
        "observed_labels_outside_known_weekly_plus_labor_day_CT_hypothesis": outside_count,
        "outside_label_examples_limited": outside,
        "gap_event_classification_under_CT_close_label_hypothesis": dict(gap_types),
        "candidate_open_minutes_without_observed_bar_by_roll": dict(candidates),
        "candidate_open_minutes_are_not_confirmed_missing_trades": True,
        "total_candidate_open_minutes_without_bar": gap_evidence["open_minutes_without_observed_bar"],
        "total_closed_minutes_between_bars": gap_evidence["closed_minutes_between_bars"],
        "after_roll_candidate_examples_limited": post_candidate_examples,
        "labor_day_2026": holiday,
        "holiday_calendar_completeness": "ONLY_LABOR_DAY_EXCEPTION_PLUS_REGULAR_HOURS",
    }


def _read_sanitized_quote(client: httpx.Client, token: str, symbol: str) -> dict:
    """Same broker independent TR o3105; summary of clocks ONLY, no price/account."""
    try:
        resp = client.post(
            MASTER_URL,
            headers={"authorization": "Bearer " + token,
                     "content-type": "application/json; charset=UTF-8",
                     "tr_cd": "o3105", "tr_cont": "N", "tr_cont_key": ""},
            json={"o3105InBlock": {"symbol": symbol}},
        )
        if resp.status_code != 200:
            return {"status": "QUOTE_HTTP_REJECTED"}
        data = resp.json()
        if not isinstance(data, dict) or str(data.get("rsp_cd", "")).strip() not in (
            "0", "0000", "00000"
        ):
            return {"status": "QUOTE_BROKER_REJECTED"}
        raw = data.get("o3105OutBlock")
        if not isinstance(raw, dict):
            return {"status": "QUOTE_BLOCK_MISSING"}
        matched = str(raw.get("Symbol", "")).strip().upper() == symbol
        if not matched:
            return {"status": "QUOTE_CONTRACT_MISMATCH"}
        return {
            "status": "READ_ONLY_QUOTE_RECEIVED",
            "exchange_date": str(raw.get("OvsDate") or "")[:8],
            "exchange_time": str(raw.get("TrdTm") or "")[:6],
            "korea_date": str(raw.get("KorDate") or "")[:8],
            "korea_time": str(raw.get("RcvTm") or "")[:6],
            "timestamp_semantics_unverified": True,
        }
    except (ValueError, httpx.RequestError):
        return {"status": "QUOTE_TRANSPORT_OR_RESPONSE_ERROR"}


def _zone_label_age(date: str, clock: str, zone: str, now: datetime):
    """Observational freshness only, NEVER evidence of exact timestamp semantics."""
    if not (len(date) == 8 and date.isascii() and date.isdigit()
            and len(clock) == 6 and clock.isascii() and clock.isdigit()):
        return None
    try:
        local = datetime.strptime(date + clock, "%Y%m%d%H%M%S").replace(
            tzinfo=ZoneInfo(zone))
    except (ValueError, ZoneInfoNotFoundError):
        return None
    return round((now - local.astimezone(timezone.utc)).total_seconds()/60, 2)


def readonly_clock_probe(symbol: str = "MNQZ26", *,
                         sleep=time.sleep, now=lambda: datetime.now(timezone.utc),
                         client: httpx.Client | None = None,
                         credentials=read_demo_credentials) -> dict:
    """One OAuth, one chart TR + one quote TR, paced. No storage, orders, or accounts."""
    if not CONTRACT.fullmatch(symbol):
        raise ValueError("INVALID_HISTORY_CONTRACT")
    owned = client is None
    if owned:
        client = httpx.Client(timeout=15, follow_redirects=False)
    try:
        key, secret = credentials()
        token = _oauth(client, key, secret)
        sample = fetch_page(client, token, symbol, None, "", 5)
        sleep(1.1)
        snapshot = _read_sanitized_quote(client, token, symbol)
        instant = now().astimezone(timezone.utc)
        newest = sample["rows"][-1] if sample["rows"] else None
        result = {
            "status": "READ_ONLY_TWO_TR_CLOCK_OBSERVATION",
            "only_requested_trs": ["o3103", "o3105"],
            "chart_contract": symbol,
            "chart_returned_bars": len(sample["rows"]),
            "chart_latest_provider_local": (
                newest["local_date"] + newest["local_time"] if newest else None),
            "chart_latest_age_minutes_if_CT": (
                _zone_label_age(newest["local_date"], newest["local_time"],
                                "America/Chicago", instant) if newest else None),
            "provider_timediff_uninterpreted": sample["provider_timediff"],
            "quote_status": snapshot["status"],
            "quote_exchange_time_age_minutes_if_CT": _zone_label_age(
                snapshot.get("exchange_date", ""),
                snapshot.get("exchange_time", ""), "America/Chicago", instant),
            "quote_korea_receive_time_age_minutes_if_KST": _zone_label_age(
                snapshot.get("korea_date", ""),
                snapshot.get("korea_time", ""), "Asia/Seoul", instant),
            "observational_snapshot_not_broker_time_spec_proof": True,
            "LS_IANA_time_basis_independently_verified": False,
            "LS_bar_start_or_close_independently_verified": False,
            "orders_or_account_requests_sent": 0,
        }
        return result
    except (HistoryError, httpx.RequestError) as exc:
        reason = str(exc) if isinstance(exc, HistoryError) else "CLOCK_PROBE_REQUEST_ERROR"
        if reason not in {
            "MISSING_DEMO_CREDENTIALS", "DEMO_AUTH_FAILED",
            "DEMO_TOKEN_MISSING", "CHART_HTTP_ERROR", "BROKER_REJECTED_CHART",
            "CHART_CONTRACT_MISMATCH", "CHART_TRANSPORT_OR_JSON_ERROR",
            "INVALID_CHART_ROWS", "INVALID_EXCHANGE_LOCAL_CLOCK",
            "INVALID_CHART_ROW", "INVALID_CHART_NUMBER", "INCONSISTENT_OHLC",
            "CONTINUATION_CURSOR_REQUIRED", "INVALID_CONTINUATION_HEADER",
        }:
            reason = "CLOCK_PROBE_STOPPED_SAFELY"
        return {"status": "STOPPED_SAFELY", "reason": reason,
                "orders_or_account_requests_sent": 0,
                "LS_IANA_time_basis_independently_verified": False}
    finally:
        if owned:
            client.close()


def close_stage1(path: Path = DEFAULT_ARCHIVE, contract: str = "MNQZ26",
                 broker_probe: dict | None = None) -> dict:
    old = temporal_gate(path, contract)
    holiday = audit_calendar(path, contract)
    blockers = list(old["research_release_blockers"])
    if holiday["observed_labels_outside_known_weekly_plus_labor_day_CT_hypothesis"]:
        blockers.append("OBSERVED_LABELS_OUTSIDE_KNOWN_CT_HOURS_NEED_MANUAL_REVIEW")
    if not holiday["labor_day_2026"]["holiday_halt_match_assuming_CT_close_labels"]:
        blockers.append("LABOR_DAY_HALT_NOT_MATCHED_IN_STAGING")
    if broker_probe is not None:
        blockers.append("BROKER_QUOTE_CLOCK_OBSERVATION_NOT_OFFICIAL_BAR_SPEC")
    return {
        "status": "STAGE1_AUDIT_COMPLETED_RESEARCH_RELEASE_BLOCKED",
        "contract": contract,
        "raw_source": "LS_DEMO_O3103_LOCAL_STAGING",
        "clock_comparison": old["regular_chicago_time_template_assumption_only"],
        "preserved_observations": old["observed_original_bars"],
        "quarantined_timestamps": old["quarantined_conflicted_timestamps"],
        "holiday_and_nontrade_diagnostic": holiday,
        "broker_clock_probe": broker_probe if broker_probe is not None else "NOT_REQUESTED",
        "gate_6_calendar_hypothesis_checked": True,
        "gate_6_LS_clock_semantics_verified": False,
        "gate_7_dataset_research_approval": "NOT_APPROVED",
        "research_release_blockers": list(dict.fromkeys(blockers)),
        "research_ready": False,
        "execution_permitted": False,
        "UTC_training_bars_exported": 0,
        "staging_modified": False,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="One-shot MNQ Stage-1 offline calendar+research gate, optional DEMO market-only probe")
    parser.add_argument("--path", type=Path, default=DEFAULT_ARCHIVE)
    parser.add_argument("--contract", default="MNQZ26")
    parser.add_argument("--probe-demo-clock", action="store_true",
                        help="OPTIONAL: DEMO OAuth + o3103/o3105 READ-ONLY; no account/order calls")
    parser.add_argument("--probe-ticks", action="store_true",
                        help="OPTIONAL: DEMO OAuth + o3103/o3116 tick/bar observation (read-only)")
    args = parser.parse_args(argv)
    try:
        # All remote probes are optional. Run offline first, so API or network
        # errors cannot prevent the local 54k bar integrity/calendar verdict.
        report = close_stage1(args.path, args.contract)
        if args.probe_demo_clock or args.probe_ticks:
            evidence = {}
            if args.probe_demo_clock:
                evidence["quote_clock"] = readonly_clock_probe(args.contract)
            if args.probe_ticks:
                evidence["tick_candle"] = readonly_tick_probe(args.contract)
            report["broker_clock_probe"] = evidence
            report["research_release_blockers"].append(
                "BROKER_CLOCK_OBSERVATIONS_NOT_OFFICIAL_TIME_FIELD_DEFINITION")
    except ValueError as exc:
        code = str(exc)
        report = {"status": "STOPPED_SAFELY",
                  "reason": code if code in (
                      "INVALID_HISTORY_CONTRACT", "STAGING_ARCHIVE_NOT_FOUND",
                      "STAGING_SCHEMA_INCOMPLETE", "STAGING_CALENDAR_READ_FAILED")
                  else "STAGE1_AUDIT_FAILED",
                  "research_ready": False, "execution_permitted": False}
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["status"] == "STAGE1_AUDIT_COMPLETED_RESEARCH_RELEASE_BLOCKED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
