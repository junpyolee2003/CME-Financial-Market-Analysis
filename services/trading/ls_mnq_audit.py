"""Credential-free, strictly read-only quality audit of staged LS DEMO MNQ bars.

A local-clock gap is only a *candidate* gap until venue time zone, sessions
and DST are independently confirmed. No rows are promoted to trading data.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime
from decimal import Decimal, InvalidOperation
import json
from pathlib import Path
import sqlite3
from urllib.parse import quote

from .data import CONTRACT
from .ls_mnq_history import DEFAULT_ARCHIVE, BAR_FIELDS, _local_clock, _variant_hash

# CME equity-index futures' customary September 2026 roll date is 2026-09-14.
# Reference only: this does not verify the provider's clock, session or trade volume.
SEP_2026_EQUITY_ROLL_LOCAL_DATE_REFERENCE = "20260914"


def _roll_window(date: str) -> str:
    return ("BEFORE_SEP14_ROLL_REFERENCE" if date < SEP_2026_EQUITY_ROLL_LOCAL_DATE_REFERENCE
            else "FROM_SEP14_ROLL_REFERENCE")


def _empty_liquidity_profile() -> dict:
    return {"observed_bars": 0, "observed_local_dates": set(),
            "reported_volume_sum": 0, "zero_volume_bars": 0,
            "short_same_date_gap_events_2_to_30m": 0}


def _public_liquidity_profile(profile: dict) -> dict:
    return {
        "observed_bars": profile["observed_bars"],
        "observed_local_dates": len(profile["observed_local_dates"]),
        "reported_volume_sum": profile["reported_volume_sum"],
        "zero_volume_bars": profile["zero_volume_bars"],
        "short_same_date_gap_events_2_to_30m": profile["short_same_date_gap_events_2_to_30m"],
        "reported_volume_per_observed_bar": (
            round(profile["reported_volume_sum"] / profile["observed_bars"], 3)
            if profile["observed_bars"] else None),
    }


def _valid_bar(row) -> bool:
    try:
        day, clock, *fields = row
        _local_clock(day, clock)
        o, h, l, c, vol = (Decimal(str(value)) for value in fields)
        tick = Decimal("0.25")
        return (all(p.is_finite() and p > 0 and p % tick == 0 for p in (o, h, l, c))
                and l <= min(o, c) <= max(o, c) <= h
                and vol.is_finite() and vol >= 0 and vol == vol.to_integral_value())
    except (ValueError, TypeError, InvalidOperation):
        return False


def audit_archive(path: Path = DEFAULT_ARCHIVE, contract: str = "MNQZ26") -> dict:
    """Scan immutable originals and quarantined variants; do not edit/create DB."""
    if not CONTRACT.fullmatch(contract):
        raise ValueError("INVALID_HISTORY_CONTRACT")
    path = Path(path)
    if not path.is_file():
        raise ValueError("STAGING_ARCHIVE_NOT_FOUND")
    uri = "file:" + quote(path.resolve().as_posix(), safe="/:") + "?mode=ro"
    try:
        with sqlite3.connect(uri, uri=True, timeout=15.0) as db:
            tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if not {"raw_bars", "bar_revisions"}.issubset(tables):
                raise ValueError("STAGING_SCHEMA_INCOMPLETE")
            originals = db.execute(
                """SELECT local_date,local_time,o,h,l,c,volume
                   FROM raw_bars WHERE contract=? AND interval_minutes=1
                   ORDER BY local_date,local_time""", (contract,))
            count = invalid_originals = gap_events = same_day_gaps = 0
            largest_gap = 0
            gaps = []
            gap_sizes = Counter()
            ct_pattern_counts = Counter()
            unexplained_gaps = []
            daily_observations = {}
            roll_profiles = {key: _empty_liquidity_profile() for key in
                             ("BEFORE_SEP14_ROLL_REFERENCE", "FROM_SEP14_ROLL_REFERENCE")}
            previous = None
            earliest = latest = None
            for row in originals:
                count += 1
                stamp = str(row[0]) + str(row[1])
                if earliest is None:
                    earliest = stamp
                latest = stamp
                if not _valid_bar(row):
                    invalid_originals += 1
                    previous = None
                    continue
                naive = datetime.strptime(stamp, "%Y%m%d%H%M%S")
                day = row[0]
                volume = int(Decimal(row[6]))
                window = roll_profiles[_roll_window(day)]
                window["observed_bars"] += 1
                window["observed_local_dates"].add(day)
                window["reported_volume_sum"] += volume
                window["zero_volume_bars"] += int(volume == 0)
                daily = daily_observations.setdefault(
                    day, {"local_date": day, "observed_bars": 0,
                          "reported_volume_sum": 0,
                          "short_same_date_gap_events_2_to_30m": 0})
                daily["observed_bars"] += 1
                daily["reported_volume_sum"] += volume
                if previous is not None:
                    prev_stamp, prev_naive = previous
                    delta = (naive - prev_naive).total_seconds() / 60
                    if delta > 1:
                        gap_events += 1
                        if prev_stamp[:8] == stamp[:8]:
                            same_day_gaps += 1
                        largest_gap = max(largest_gap, int(delta))
                        event = {"from_exchange_local": prev_stamp,
                                 "to_exchange_local": stamp,
                                 "elapsed_local_minutes": int(delta),
                                 "same_local_date": prev_stamp[:8] == stamp[:8]}
                        gaps.append(event)
                        gap_sizes[int(delta)] += 1
                        if (prev_stamp[:8] == stamp[:8]
                                and 2 <= delta <= 30):
                            window["short_same_date_gap_events_2_to_30m"] += 1
                            daily["short_same_date_gap_events_2_to_30m"] += 1
                        # This is ONLY a clock-pattern hypothesis, not a
                        # verified session calendar or IANA time zone.
                        if prev_naive.weekday() == 4 and prev_naive.strftime("%H%M") == "1600" and (
                            naive.weekday() == 6 and naive.strftime("%H%M") == "1701"
                        ) and int(delta) == 2941:
                            ct_pattern_counts["WEEKEND_CT_HYPOTHESIS"] += 1
                        elif prev_naive.weekday() in (0, 1, 2, 3) and (
                            prev_naive.strftime("%H%M") == "1600"
                            and naive.strftime("%H%M") == "1701"
                            and int(delta) == 61
                        ):
                            ct_pattern_counts["MAINTENANCE_CT_HYPOTHESIS"] += 1
                        else:
                            unexplained_gaps.append(event)
                previous = (stamp, naive)
            # These are top *local-clock intervals*, NOT verified missing bars.
            gaps.sort(key=lambda g: g["elapsed_local_minutes"], reverse=True)
            unexplained_gaps.sort(key=lambda g: g["elapsed_local_minutes"], reverse=True)
            # Narrow calendar window reveals whether Z26 data sparsity changes
            # around CME's customary Sep 2026 quarterly roll date.
            roll_window_dates = [daily_observations[d] for d in sorted(daily_observations)
                                 if "20260908" <= d <= "20260920"]
            lowest_weekdays = sorted(
                (item for date, item in daily_observations.items()
                 if datetime.strptime(date, "%Y%m%d").weekday() < 5),
                key=lambda item: (item["observed_bars"], item["local_date"]))[:8]
            revisions = db.execute(
                """SELECT r.local_date,r.local_time,r.o,r.h,r.l,r.c,r.volume,
                          r.variant_hash,r.changed_fields,b.o,b.h,b.l,b.c,b.volume
                   FROM bar_revisions r LEFT JOIN raw_bars b
                     ON b.contract=r.contract AND b.interval_minutes=r.interval_minutes
                    AND b.local_date=r.local_date AND b.local_time=r.local_time
                   WHERE r.contract=? AND r.interval_minutes=1""",
                (contract,))
            revision_count = invalid_revisions = 0
            conflicting_keys = set()
            for row in revisions:
                revision_count += 1
                conflicting_keys.add((row[0], row[1]))
                invalid = not _valid_bar(row[:7])
                if not invalid:
                    try:
                        recorded_fields = json.loads(row[8])
                        original = row[9:14]
                        expected_fields = ([field for field, old, new in
                                            zip(BAR_FIELDS, original, row[2:7])
                                            if Decimal(str(old)) != Decimal(str(new))]
                                           if all(v is not None for v in original) else None)
                        invalid = (
                            _variant_hash(tuple(str(v) for v in row[2:7])) != row[7]
                            or not isinstance(recorded_fields, list)
                            or not expected_fields
                            or recorded_fields != expected_fields
                        )
                    except (ValueError, TypeError, InvalidOperation):
                        invalid = True
                invalid_revisions += int(invalid)
            checkpoint = "NOT_CAPTURED"
            if "history_checkpoints" in tables:
                state = db.execute(
                    """SELECT state FROM history_checkpoints
                       WHERE contract=? AND interval_minutes=1""", (contract,)).fetchone()
                if state:
                    checkpoint = state[0]
            provider_diffs = []
            if "retrieval_pages" in tables:
                cols = {r[1] for r in db.execute("PRAGMA table_info(retrieval_pages)")}
                if "provider_timediff" in cols:
                    provider_diffs = [r[0] for r in db.execute(
                        """SELECT DISTINCT provider_timediff FROM retrieval_pages
                           WHERE contract=? AND interval_minutes=1 AND provider_timediff IS NOT NULL
                           ORDER BY provider_timediff LIMIT 12""", (contract,))]
    except sqlite3.DatabaseError as exc:
        raise ValueError("STAGING_SQLITE_READ_FAILURE") from exc
    failed = bool(invalid_originals or invalid_revisions)
    return {
        "status": "STAGING_INTEGRITY_FAILURE" if failed else "STAGED_AUDIT_UNVERIFIED",
        "contract": contract,
        "staged_unique_1m_bars": count,
        "earliest_exchange_local": earliest,
        "latest_exchange_local": latest,
        "invalid_original_ohlcv": invalid_originals,
        "quarantined_revision_variants": revision_count,
        "invalid_quarantined_revisions": invalid_revisions,
        "unresolved_conflicted_bars": len(conflicting_keys),
        "local_gap_events_unclassified": gap_events,
        "same_local_date_gap_events_unclassified": same_day_gaps,
        "largest_local_gap_minutes": largest_gap,
        "top_local_gap_examples": gaps[:5],
        "gap_elapsed_minutes_histogram": [
            {"elapsed_local_minutes": minutes, "events": amount}
            for minutes, amount in sorted(gap_sizes.items())
        ],
        "ct_session_pattern_only_hypothesis": {
            "maintenance_61m": ct_pattern_counts["MAINTENANCE_CT_HYPOTHESIS"],
            "weekend_2941m": ct_pattern_counts["WEEKEND_CT_HYPOTHESIS"],
            "assumed_iana_timezone": "America/Chicago",
            "independently_verified": False,
        },
        "unexplained_local_gap_events": len(unexplained_gaps),
        "top_unexplained_local_gap_examples": unexplained_gaps[:10],
        "september_2026_equity_roll_reference": {
            "calendar_date": "2026-09-14",
            "source": "https://www.cmegroup.com/trading/equity-index/rolldates.html",
            "interpretation": "CUSTOMARY_ROLL_REFERENCE_NOT_LS_LIQUIDITY_PROOF",
            "provider_local_timezone_verified": False,
        },
        "liquidity_observation_by_roll_reference": {
            label: _public_liquidity_profile(profile)
            for label, profile in roll_profiles.items()
        },
        "local_date_observations_near_september_roll": roll_window_dates,
        "lowest_observed_weekday_date_examples": lowest_weekdays,
        "daily_rows_are_not_full_session_completeness": True,
        "reported_volume_units_independently_verified": False,
        "unexplained_gaps_include_absent_trade_minutes_or_provider_omissions": True,
        "local_gaps_are_not_verified_missing_bars": True,
        "backfill_checkpoint_state": checkpoint,
        "provider_timediff_values_uninterpreted": provider_diffs,
        "original_bars_immutable": True,
        "revisions_quarantined_from_training": True,
        "timestamp_timezone_verified": False,
        "bar_close_semantics_verified": False,
        "session_calendar_verified": False,
        "history_depth_limit_verified": False,
        "research_ready": False,
        "execution_permitted": False,
        "source": "LOCAL_LS_DEMO_O3103_STAGING_READ_ONLY",
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Offline read-only LS MNQ staging integrity audit")
    parser.add_argument("--contract", default="MNQZ26")
    parser.add_argument("--path", type=Path, default=DEFAULT_ARCHIVE)
    args = parser.parse_args(argv)
    try:
        result = audit_archive(args.path, args.contract)
    except ValueError as exc:
        result = {"status": "STOPPED_SAFELY", "reason": str(exc),
                  "research_ready": False, "execution_permitted": False}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["status"] == "STAGED_AUDIT_UNVERIFIED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
