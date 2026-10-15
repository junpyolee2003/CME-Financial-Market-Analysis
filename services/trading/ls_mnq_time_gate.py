"""LS DEMO MNQ Stage-1 temporal evidence + research release gate.

Credential-free, offline, read-only diagnostics for a STAGING archive.
CME schedule pattern agreement is NOT independent verification of the
provider's IANA time zone, its `timediff`, or minute bar start/end labels.
Never materialize UTC bars, alter first-seen observations, or enable orders.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timedelta
import json
from pathlib import Path
import sqlite3
from urllib.parse import quote

from .data import CONTRACT
from .ls_mnq_audit import audit_archive
from .ls_mnq_history import DEFAULT_ARCHIVE, _local_clock

# This is a historical comparison boundary, NOT a contract-roll command.
ROLL_REFERENCE_DATE = "20260914"
# Only common 2026 US equity-index regular week pattern; exceptions and holidays
# require separately sourced date/product-specific CME schedules.
CME_CENTRAL_REGULAR_TEMPLATE_SOURCE = (
    "https://www.cmegroup.com/markets/equities/nasdaq/micro-e-mini-nasdaq-100.html"
)
LS_O3103_CATALOG_SOURCE = "https://openapi.ls-sec.co.kr/apiservice"


def _regular_week_minute(minute_start: datetime) -> bool:
    """Conjectured America/Chicago wall-clock regular Globex minute (not a holiday calendar)."""
    day = minute_start.weekday()
    hour = minute_start.hour
    if day == 5:
        return False
    if day == 6:
        return hour >= 17
    if day == 4:
        return hour < 16
    return hour < 16 or hour >= 17


def _template_match(stamp: datetime, basis: str) -> bool:
    if basis == "BAR_CLOSE_LABEL":
        return _regular_week_minute(stamp - timedelta(minutes=1))
    if basis == "BAR_START_LABEL":
        return _regular_week_minute(stamp)
    raise ValueError("INVALID_BASIS")


def temporal_gate(path: Path = DEFAULT_ARCHIVE, contract: str = "MNQZ26") -> dict:
    """Compare two possible minute-label conventions without blessing either."""
    if not CONTRACT.fullmatch(contract):
        raise ValueError("INVALID_HISTORY_CONTRACT")
    # Existing full archive auditor validates OHLCV and quarantined variants first.
    quality = audit_archive(path, contract)
    path = Path(path)
    uri = "file:" + quote(path.resolve().as_posix(), safe="/:") + "?mode=ro"
    post_total = pre_total = 0
    post_boundary = Counter()
    by_basis = {
        "BAR_CLOSE_LABEL": Counter(),
        "BAR_START_LABEL": Counter(),
    }
    date_counts = Counter()
    eligible_post = 0
    try:
        with sqlite3.connect(uri, uri=True, timeout=15.0) as db:
            # Only count clean originals for prospective, still-unapproved
            # investigation; conflicting dates/times are never selected.
            conflicts = {
                (day, clock)
                for day, clock in db.execute(
                    """SELECT DISTINCT local_date,local_time FROM bar_revisions
                       WHERE contract=? AND interval_minutes=1""",
                    (contract,))
            }
            for day, clock in db.execute(
                """SELECT local_date,local_time FROM raw_bars
                   WHERE contract=? AND interval_minutes=1
                   ORDER BY local_date,local_time""", (contract,)
            ):
                _local_clock(day, clock)
                if day < ROLL_REFERENCE_DATE:
                    pre_total += 1
                    continue
                post_total += 1
                date_counts[day] += 1
                if (day, clock) in conflicts:
                    continue
                # 2026-10-15 data ends mid-session, which is fine for this
                # bar-level pattern. We do not claim a completed daily session.
                stamp = datetime.strptime(day + clock, "%Y%m%d%H%M%S")
                eligible_post += 1
                if clock in ("160000", "170000", "170100"):
                    post_boundary[clock] += 1
                for basis, counter in by_basis.items():
                    if _template_match(stamp, basis):
                        counter["inside_template"] += 1
                    else:
                        counter["outside_template"] += 1
            # Count full 1380-bar *local-date* observations as clock pattern
            # evidence only. No inference of complete trading sessions.
    except sqlite3.DatabaseError as exc:
        raise ValueError("STAGING_SQLITE_READ_FAILURE") from exc

    close_out = by_basis["BAR_CLOSE_LABEL"]["outside_template"]
    open_out = by_basis["BAR_START_LABEL"]["outside_template"]
    candidate = (
        "BAR_CLOSE_PATTERN_FAVORED_NOT_VERIFIED" if close_out < open_out
        else "BAR_START_PATTERN_FAVORED_NOT_VERIFIED" if open_out < close_out
        else "AMBIGUOUS_NOT_VERIFIED"
    )
    structural_ok = (
        quality["invalid_original_ohlcv"] == 0
        and quality["invalid_quarantined_revisions"] == 0
        and quality["staged_unique_1m_bars"] == pre_total + post_total
        and post_total > 0
    )
    blockers = [
        "LS_O3103_DATE_TIME_IANA_ZONE_NOT_INDEPENDENTLY_VERIFIED",
        "LS_O3103_MINUTE_BAR_OPEN_VS_CLOSE_NOT_INDEPENDENTLY_VERIFIED",
        "LS_O3103_TIMEDIFF_DEFINITION_UNVERIFIED",
        "CME_2026_DATE_SPECIFIC_HOLIDAY_SESSION_CALENDAR_UNVERIFIED",
        "CONTRACT_ROLL_AND_PIT_MACRO_JOIN_NOT_VERIFIED",
        "CME_DEMO_ACCOUNT_FEED_AND_ORDER_PERMISSION_UNVERIFIED",
    ]
    if not structural_ok:
        blockers.insert(0, "ORIGINAL_OR_REVISION_STRUCTURAL_INTEGRITY_FAILED")
    if quality["unresolved_conflicted_bars"]:
        blockers.append("UNRESOLVED_REVISION_TIMESTAMPS_EXCLUDE_FROM_TRAINING")
    if quality["unexplained_local_gap_events"]:
        blockers.append("BAR_EMISSION_POLICY_AND_RESIDUAL_GAPS_UNVERIFIED")

    return {
        "status": "STAGE1_RESEARCH_DATASET_NOT_APPROVED",
        "source": "LOCAL_LS_DEMO_O3103_STAGING_OFFLINE_READ_ONLY",
        "contract": contract,
        "observed_original_bars": pre_total + post_total,
        "roll_reference_date_unverified_provider_local": "2026-09-14",
        "pre_reference_bars": pre_total,
        "post_reference_bars": post_total,
        "post_reference_unconflicted_bars_checked": eligible_post,
        "quarantined_conflicted_timestamps": quality["unresolved_conflicted_bars"],
        "post_reference_label_boundary_examples": {
            "16:00": post_boundary["160000"],
            "17:00": post_boundary["170000"],
            "17:01": post_boundary["170100"],
        },
        "regular_chicago_time_template_assumption_only": {
            "IANA_zone_hypothesis": "America/Chicago",
            "source": CME_CENTRAL_REGULAR_TEMPLATE_SOURCE,
            "holiday_exceptions_applied": False,
            "clock_basis_candidates": {
                name: {
                    "inside_template": counted["inside_template"],
                    "outside_template": counted["outside_template"],
                } for name, counted in by_basis.items()
            },
            "relative_best_fit": candidate,
            "independently_verified": False,
        },
        "post_reference_1380_bar_local_dates": sum(
            1 for num in date_counts.values() if num == 1380
        ),
        "post_reference_local_dates_including_partial_dates": len(date_counts),
        "post_reference_daily_1380_is_not_a_verified_session": True,
        "original_ohlcv_valid": quality["invalid_original_ohlcv"] == 0,
        "revision_ohlcv_valid": quality["invalid_quarantined_revisions"] == 0,
        "unexplained_gap_events_not_proven_missing_bars": quality[
            "unexplained_local_gap_events"
        ],
        "ls_api_o3103_catalog": LS_O3103_CATALOG_SOURCE,
        "provider_timediff_uninterpreted": quality[
            "provider_timediff_values_uninterpreted"
        ],
        "research_release_blockers": blockers,
        "research_ready": False,
        "timestamp_timezone_verified": False,
        "bar_close_semantics_verified": False,
        "session_calendar_verified": False,
        "utc_bars_emitted": 0,
        "training_dataset_exported": False,
        "execution_permitted": False,
    }


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Offline Stage-1 clock comparison and research approval gate; NO ORDERS")
    p.add_argument("--path", type=Path, default=DEFAULT_ARCHIVE)
    p.add_argument("--contract", default="MNQZ26")
    args = p.parse_args(argv)
    try:
        result = temporal_gate(args.path, args.contract)
    except (ValueError, sqlite3.DatabaseError) as exc:
        result = {
            "status": "STOPPED_SAFELY",
            "reason": str(exc) if str(exc) in (
                "INVALID_HISTORY_CONTRACT", "STAGING_ARCHIVE_NOT_FOUND",
                "STAGING_SCHEMA_INCOMPLETE", "STAGING_SQLITE_READ_FAILURE",
                "INVALID_EXCHANGE_LOCAL_CLOCK", "NON_MINUTE_EXCHANGE_CLOCK"
            ) else "STAGING_AUDIT_FAILED",
            "research_ready": False, "execution_permitted": False,
        }
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0 if result["status"] == "STAGE1_RESEARCH_DATASET_NOT_APPROVED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
