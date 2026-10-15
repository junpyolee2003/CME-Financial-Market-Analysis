"""Bounded, independent broker-clock/tick evidence for MNQ Stage 1.

Only LS DEMO read-only o3103/o3105/o3116, no account/order endpoints.
No SQLite writes. This diagnostic does not automatically release trading data.
The completed-minute tick comparison is intentionally independent of a
guessed UTC offset: all tick/bar labels share LS's alleged local time basis.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
import hashlib
import json
import re
import sqlite3
import time
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx

from .data import CONTRACT
from .ls_auth_probe import read_demo_credentials
from .ls_mnq_history import DEFAULT_ARCHIVE, HistoryError, _oauth, fetch_page
from .ls_mnq_quote_probe import MASTER_URL
from .ls_mnq_final_gate import close_stage1

TRADES = "o3116"
QUOTE = "o3105"
MAX_TICK_PAGES = 80
PACE_SECONDS = 1.1
DATE = re.compile(r"^\d{8}$")
TIME = re.compile(r"^\d{6}$")
CHICAGO = ZoneInfo("America/Chicago")
KOREA = ZoneInfo("Asia/Seoul")


def _dt(day: object, clock: object) -> datetime | None:
    if not isinstance(day, str) or not DATE.fullmatch(day):
        return None
    if not isinstance(clock, str) or not TIME.fullmatch(clock):
        return None
    try:
        return datetime.strptime(day + clock, "%Y%m%d%H%M%S")
    except ValueError:
        return None


def quote_clock_evidence(block: dict, chart_timediff: str | None) -> dict:
    """Compare *two independently labeled provider clocks* for same quote."""
    exchange = _dt(block.get("OvsDate"), block.get("TrdTm"))
    korean = _dt(block.get("KorDate"), block.get("RcvTm"))
    result = {
        "status": "INSUFFICIENT_QUOTE_CLOCK_FIELDS",
        "LS_provider_timezone_verified": False,
        "LS_bar_label_verified": False,
        "LS_timediff_definition_officially_verified": False,
        "IANA_assumption_for_comparison": "America/Chicago",
    }
    if exchange is None or korean is None:
        return result
    observed = int(round((exchange-korean).total_seconds()/60))
    chicago_utc = exchange.replace(tzinfo=CHICAGO).astimezone(timezone.utc)
    korea_utc = korean.replace(tzinfo=KOREA).astimezone(timezone.utc)
    recv_lag = round((korea_utc-chicago_utc).total_seconds(), 3)
    implied_timediff = Decimal(observed) / Decimal(60)
    matches = None
    if chart_timediff is not None:
        try:
            matches = Decimal(str(chart_timediff)) == implied_timediff
        except (InvalidOperation, ValueError):
            matches = False
    result.update({
        "status": "OBSERVED_TWO_PROVIDER_CLOKS",
        "exchange_minus_korea_minutes": observed,
        "expected_exchange_minus_korea_minutes_if_chicago": int(
            (exchange.replace(tzinfo=CHICAGO).utcoffset()
             - korean.replace(tzinfo=KOREA).utcoffset()).total_seconds()/60),
        "same_instant_lag_seconds_if_chicago_and_seoul": recv_lag,
        "within_three_minutes_if_chicago_and_seoul": abs(recv_lag) <= 180,
        "provider_timediff_value": chart_timediff,
        "timediff_matches_observed_exchange_minus_korea_hours": matches,
        "provider_IANA_and_DST_not_proven_from_single_date": True,
    })
    return result


def chart_vs_trade_clock_evidence(chart_rows: list[dict],
                                  quote_block: dict) -> dict:
    """Use exchange-local same-contract trade time to inspect live chart labels.

    If the provider returns a currently forming candle with a label one minute
    AHEAD of the latest trade's minute, that is direct, independent evidence
    of a *close-time-labelled forming candle*. Never infer UTC from this.
    Quote can be delayed and may be older than current chart; expose this.
    """
    trade = _dt(quote_block.get("OvsDate"), quote_block.get("TrdTm"))
    last = max((
        (dt for row in chart_rows if
         (dt := _dt(row.get("local_date"), row.get("local_time"))) is not None)
    ), default=None)
    result = {
        "status": "NOT_COMPARABLE",
        "possible_delayed_quote_or_incomplete_bar": True,
        "bar_label_vendor_verified": False,
    }
    if trade is None or last is None:
        return result
    minutes_ahead = int((last-trade.replace(second=0)).total_seconds()/60)
    result.update({
        "status": "CHART_VS_LATEST_TRADE_CLOCK_OBSERVED",
        "minute_label_minus_trade_minute": minutes_ahead,
        "chart_labels_next_minute_while_latest_trade_in_previous_minute": (
            minutes_ahead == 1),
        "chart_label_equal_to_latest_trade_minute": minutes_ahead == 0,
        "trade_second_in_minute": trade.second,
        "inference": ("FORMING_BAR_CLOSE_LABEL_SUPPORTED_NOT_VENDOR_PROOF"
                      if minutes_ahead == 1 else
                      "POTENTIALLY_STALE_OR_DIFFERENT_BAR_SEMANTICS"),
    })
    return result


def _safe_tick(raw: object):
    if not isinstance(raw, dict):
        return None
    dt = _dt(raw.get("ovsdate"), raw.get("ovstime"))
    if dt is None:
        return None
    try:
        price = Decimal(str(raw["price"]))
        volume = Decimal(str(raw.get("cvolume", "0")))
        if not price.is_finite() or price <= 0 or not volume.is_finite() or volume < 0:
            return None
    except (KeyError, InvalidOperation, ValueError, TypeError):
        return None
    return dt, price, volume


def completed_tick_evidence(chart_rows: list[dict], tick_rows: list[dict],
                            *, confirmation_lag_minutes: int = 3) -> dict:
    """Compare completed minute labels. No partial candles or guessed UTC joins.

    Excludes last 3 minutes relative to the MAXIMUM actual tick timestamp,
    and ticks stamped exactly :00 seconds (ambiguous boundary convention).
    The comparator needs distinct *minutes* and discriminating tick prices;
    it does not claim reconstructability of minute OHLC from a partial tape.
    """
    valid_ticks = [t for row in tick_rows if (t := _safe_tick(row)) is not None]
    if not valid_ticks:
        return {
            "status": "INSUFFICIENT_VALID_TICKS",
            "valid_ticks": 0, "research_ready": False,
            "bar_label_verified": False,
        }
    latest = max(t[0] for t in valid_ticks)
    cutoff = (latest - timedelta(minutes=confirmation_lag_minutes)).replace(
        second=0, microsecond=0)
    chart = {}
    for r in chart_rows:
        dt = _dt(r.get("local_date"), r.get("local_time"))
        if dt is not None:
            try:
                hi, lo = Decimal(r["high"]), Decimal(r["low"])
                if hi >= lo:
                    chart[dt] = lo, hi
            except (KeyError, ValueError, TypeError, InvalidOperation):
                pass

    results = {
        "valid_tape_ticks": len(valid_ticks),
        "tick_pages_may_be_partial_history": True,
        "cutoff_relative_to_latest_tick_minutes": confirmation_lag_minutes,
        "recent_or_boundary_ticks_excluded": 0,
        "eligible_older_ticks": 0,
        "eligible_distinct_tick_minutes": 0,
        "candle_range_matches_by_label": {
            "BAR_START": 0, "BAR_CLOSE": 0,
        },
        "candle_range_mismatches_by_label": {
            "BAR_START": 0, "BAR_CLOSE": 0,
        },
        "tick_minute_absent_from_both_candidate_candles": 0,
        "start_only_prices": 0,
        "close_only_prices": 0,
        "both_labels_price_compatible": 0,
        "neither_label_price_compatible": 0,
        "tick_sample_can_establish_complete_minute_volume": False,
        "full_OHLCV_reconstruction_claimed": False,
        "bar_label_verified": False,
        "research_ready": False,
    }
    minute_labels = set()
    minute_label_outcomes = {}
    for dt, price, volume in valid_ticks:
        minute = dt.replace(second=0, microsecond=0)
        if dt >= cutoff or dt.second == 0:
            results["recent_or_boundary_ticks_excluded"] += 1
            continue
        results["eligible_older_ticks"] += 1
        minute_labels.add(minute)
        candidate = {"BAR_START": minute,
                     "BAR_CLOSE": minute + timedelta(minutes=1)}
        good = {}
        present_count = 0
        for name, label in candidate.items():
            v = chart.get(label)
            if v is None:
                good[name] = False
                continue
            present_count += 1
            good[name] = v[0] <= price <= v[1]
            target = ("candle_range_matches_by_label" if good[name]
                      else "candle_range_mismatches_by_label")
            results[target][name] += 1
        if present_count == 0:
            results["tick_minute_absent_from_both_candidate_candles"] += 1
        a, b = good["BAR_START"], good["BAR_CLOSE"]
        summary = minute_label_outcomes.setdefault(minute, {
            "start_matches": 0, "start_mismatches": 0,
            "close_matches": 0, "close_mismatches": 0,
        })
        for label, passed in (("start", a), ("close", b)):
            summary[f"{label}_matches" if passed else f"{label}_mismatches"] += 1
        if a and b:
            results["both_labels_price_compatible"] += 1
        elif a:
            results["start_only_prices"] += 1
        elif b:
            results["close_only_prices"] += 1
        else:
            results["neither_label_price_compatible"] += 1
    results["eligible_distinct_tick_minutes"] = len(minute_labels)
    results["minute_level_evidence"] = {
        "minutes_with_start_range_mismatch": sum(v["start_mismatches"] > 0 for v in minute_label_outcomes.values()),
        "minutes_with_close_range_mismatch": sum(v["close_mismatches"] > 0 for v in minute_label_outcomes.values()),
        "minutes_with_all_ticks_close_compatible": sum(v["close_matches"] > 0 and v["close_mismatches"] == 0 for v in minute_label_outcomes.values()),
        "minutes_with_all_ticks_start_compatible": sum(v["start_matches"] > 0 and v["start_mismatches"] == 0 for v in minute_label_outcomes.values()),
    }
    start, close = results["start_only_prices"], results["close_only_prices"]
    m = results["minute_level_evidence"]
    if len(minute_labels) < 3 or results["eligible_older_ticks"] < 30:
        status = "INSUFFICIENT_OLDER_COMPLETED_MINUTES"
    elif (close >= 10 and start == 0
          and m["minutes_with_start_range_mismatch"] >= 2
          and m["minutes_with_close_range_mismatch"] == 0
          and m["minutes_with_all_ticks_close_compatible"] >= 3):
        status = "CLOSE_LABEL_SUPPORTED_BY_COMPLETED_TICKS_NOT_CERTIFIED"
    elif (start >= 10 and close == 0
          and m["minutes_with_close_range_mismatch"] >= 2
          and m["minutes_with_start_range_mismatch"] == 0
          and m["minutes_with_all_ticks_start_compatible"] >= 3):
        status = "START_LABEL_SUPPORTED_BY_COMPLETED_TICKS_NOT_CERTIFIED"
    elif start > 0 and close > 0:
        status = "CONFLICTING_COMPLETED_TICK_EVIDENCE"
    else:
        status = "NO_DISCRIMINATING_COMPLETED_TICK_EVIDENCE"
    results["status"] = status
    return results


def readonly_multi_page_evidence(symbol="MNQZ26", *, max_tick_pages=60,
                                  sleep=time.sleep, client=None,
                                  credentials=read_demo_credentials) -> dict:
    """One OAuth, max 1 chart, 1 quote, and bounded read-only tick pages, no writes."""
    if not CONTRACT.fullmatch(symbol) or not 1 <= max_tick_pages <= MAX_TICK_PAGES:
        raise ValueError("INVALID_BOUNDED_MARKET_QUERY")
    owned = client is None
    if owned:
        client = httpx.Client(timeout=15, follow_redirects=False)
    response = {
        "status": "STOPPED_SAFELY",
        "requested_contract": symbol,
        "allowed_market_TRs": ["o3103", "o3105", "o3116"],
        "orders_or_account_TRs_sent": 0, "research_ready": False,
        "execution_permitted": False,
    }
    try:
        key, secret = credentials()
        token = _oauth(client, key, secret)
        chart = fetch_page(client, token, symbol, None, "", 180)
        response["chart_bars"] = len(chart["rows"])
        sleep(PACE_SECONDS)
        qr = client.post(
            MASTER_URL,
            headers={"authorization": "Bearer " + token,
                     "content-type": "application/json; charset=UTF-8",
                     "tr_cd": QUOTE, "tr_cont": "N", "tr_cont_key": ""},
            json={"o3105InBlock": {"symbol": symbol}},
        )
        if qr.status_code == 200:
            q = qr.json()
            if (isinstance(q, dict) and str(q.get("rsp_cd", "")).strip()
                    in ("0", "0000", "00000")
                    and isinstance(q.get("o3105OutBlock"), dict)
                    and str(q["o3105OutBlock"].get("Symbol", "")).upper() == symbol):
                response["clock_evidence"] = quote_clock_evidence(
                    q["o3105OutBlock"], chart["provider_timediff"])
                response["chart_vs_trade_clock_evidence"] = (
                    chart_vs_trade_clock_evidence(
                        chart["rows"], q["o3105OutBlock"]))
            else:
                response["clock_evidence"] = {"status": "QUOTE_UNAVAILABLE"}
        else:
            response["clock_evidence"] = {"status": "QUOTE_UNAVAILABLE"}

        rows = []
        cursor = 0
        seen_cursors = set()
        header_key = ""
        seen_fingerprints = set()
        page_count = 0
        stop = "PAGE_CAP_REACHED"
        for i in range(max_tick_pages):
            sleep(PACE_SECONDS)
            tr = client.post(
                MASTER_URL,
                headers={"authorization": "Bearer " + token,
                         "content-type": "application/json; charset=UTF-8",
                         "tr_cd": TRADES, "tr_cont": "Y" if i else "N",
                         "tr_cont_key": header_key if i else ""},
                json={"o3116InBlock": {
                    "gubun": "0", "shcode": symbol,
                    "readcnt": 1000, "cts_seq": cursor}},
            )
            if tr.status_code != 200:
                stop = "TICK_HTTP_UNAVAILABLE"
                break
            payload = tr.json()
            if not isinstance(payload, dict) or str(payload.get("rsp_cd", "")).strip() not in (
                    "0", "0000", "00000"):
                stop = "TICK_BROKER_REJECTED"
                break
            batch = payload.get("o3116OutBlock1")
            head = payload.get("o3116OutBlock")
            if not isinstance(batch, list) or not isinstance(head, dict):
                stop = "TICK_RESPONSE_SHAPE_UNVERIFIED"
                break
            if not batch or len(batch) > 1000:
                stop = "TICK_PAGE_EMPTY_OR_EXCEEDED_BOUNDS"
                break
            page_count += 1
            # Broker data stays in volatile process memory; compare repeated
            # pages by cryptographic fingerprint, never export raw ticks.
            digest = hashlib.sha256(json.dumps(
                batch, ensure_ascii=False, sort_keys=True
            ).encode()).hexdigest()
            if digest in seen_fingerprints:
                stop = "REPEATED_TICK_PAGE_STOPPED"
                break
            seen_fingerprints.add(digest)
            rows.extend(batch)
            next_token = str(head.get("cts_seq", "")).strip()
            if not re.fullmatch(r"[0-9]{1,12}", next_token):
                stop = "UNUSABLE_TICK_CURSOR"
                break
            next_cursor = int(next_token)
            if next_cursor == 0 or next_cursor in seen_cursors or next_cursor == cursor:
                stop = "TICK_CURSOR_END_OR_REPEAT"
                break
            seen_cursors.add(next_cursor)
            cursor = next_cursor
            broker_header = tr.headers.get("tr_cont_key", "").strip()
            if (len(broker_header) > 18 or
                    any(ord(ch) < 32 or ord(ch) > 126 for ch in broker_header)):
                stop = "UNSAFE_TICK_CONTINUATION_HEADER"
                break
            header_key = broker_header
            current_evidence = completed_tick_evidence(chart["rows"], rows)
            if current_evidence["status"] in (
                "START_LABEL_SUPPORTED_BY_COMPLETED_TICKS_NOT_CERTIFIED",
                "CLOSE_LABEL_SUPPORTED_BY_COMPLETED_TICKS_NOT_CERTIFIED",
                "CONFLICTING_COMPLETED_TICK_EVIDENCE",
            ):
                stop = "SUFFICIENT_COMPLETED_TICK_SAMPLE_STOPPED"
                break
        response.update({
            "status": "BOUNDED_READ_ONLY_MARKET_EVIDENCE",
            "tick_pages_processed": page_count,
            "tick_total_rows_received": len(rows),
            "tick_pagination_stop_reason": stop,
            "completed_tick_evidence": completed_tick_evidence(
                chart["rows"], rows),
            "provider_timediff_uninterpreted_as_official_spec": chart[
                "provider_timediff"],
            "IANA_timezone_verified": False,
            "bar_label_vendor_verified": False,
            "provider_historical_coverage_verified": False,
        })
        return response
    except (HistoryError, httpx.RequestError, ValueError) as exc:
        if isinstance(exc, HistoryError):
            safe = str(exc)
            if safe not in {
                "MISSING_DEMO_CREDENTIALS", "DEMO_AUTH_FAILED", "DEMO_TOKEN_MISSING",
                "BROKER_REJECTED_CHART", "CHART_HTTP_ERROR",
                "CHART_CONTRACT_MISMATCH", "CHART_TRANSPORT_OR_JSON_ERROR",
            }:
                safe = "READ_ONLY_MARKET_EVIDENCE_UNAVAILABLE"
        else:
            safe = "READ_ONLY_MARKET_EVIDENCE_UNAVAILABLE"
        response["reason"] = safe
        return response
    finally:
        if owned:
            client.close()


def main(argv=None):
    ap = argparse.ArgumentParser(description="Strict read-only completed-minute MNQ evidence + offline local QA")
    ap.add_argument("--path", type=Path, default=DEFAULT_ARCHIVE)
    ap.add_argument("--contract", default="MNQZ26")
    ap.add_argument("--tick-pages", type=int, default=60)
    args = ap.parse_args(argv)
    # Archive is analyzed first; broker errors cannot erase the offline QA.
    try:
        verdict = close_stage1(args.path, args.contract)
        verdict["independent_market_observations"] = readonly_multi_page_evidence(
            args.contract, max_tick_pages=args.tick_pages)
        verdict["gate_7_dataset_research_approval"] = "NOT_APPROVED"
        verdict["research_ready"] = False
        verdict["execution_permitted"] = False
        verdict["final_release_requires_provider_or_sufficient_verified_evidence"] = True
    except ValueError:
        verdict = {
            "status": "STOPPED_SAFELY", "reason": "INVALID_OR_UNAVAILABLE_ARCHIVE",
            "research_ready": False, "execution_permitted": False,
        }
    print(json.dumps(verdict, ensure_ascii=False, indent=2))
    return 0 if verdict["status"] != "STOPPED_SAFELY" else 1


if __name__ == "__main__":
    raise SystemExit(main())
