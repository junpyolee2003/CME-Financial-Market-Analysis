"""One read-only DEMO o3103-minute / o3116-trade tick comparison.

Tick-level observations can favor a candle start/end convention without proving
the undocumented LS o3103 time zone or timediff semantics. Do not write DB,
log tokens/trades/prices, or promote a research dataset from this output.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
import re
import time

import httpx

from .data import CONTRACT
from .ls_auth_probe import read_demo_credentials
from .ls_mnq_history import _oauth, fetch_page, HistoryError
from .ls_mnq_quote_probe import MASTER_URL

# 2026-07-29 archive of the official LS o3116 field catalogue. The input
# gubun value below is an UNVERIFIED legacy default, not an official enum.
LS_TICK_SCHEMA_REFERENCE = (
    "https://github.com/HgFinance/multi_agent/blob/main/"
    "docs/06-integrations/ls-openapi/05-overseas-futures/01-d61d4f85.md"
)
TICK_TIME = re.compile(r"^[0-9]{6}$")
TICK_DATE = re.compile(r"^[0-9]{8}$")


def _time(value: object, pattern, fmt: str) -> datetime | None:
    s = str(value or "").strip()
    if not pattern.fullmatch(s):
        return None
    try:
        return datetime.strptime(s, fmt)
    except ValueError:
        return None


def compare_ticks_to_candles(chart_rows: list[dict], ticks: list[dict]) -> dict:
    """Count matching price ranges under start/close labels; never copy prices to report.

    Each tick's hour/minute is an exact local wall-clock label under an
    assumption, NOT yet verified as the exchange's IANA UTC-convertible zone.
    Only the existence of matching minute records can be tested. A single
    recent tick page may not cover entire minutes, so OHLCV reconstruction
    or no-trade-minute validation is NOT attempted.
    """
    candles = {}
    for row in chart_rows:
        dt = _time(str(row.get("local_date") or "") + str(row.get("local_time") or ""),
                   re.compile(r"^[0-9]{14}$"), "%Y%m%d%H%M%S")
        if dt is not None:
            try:
                lo, hi = Decimal(row["low"]), Decimal(row["high"])
            except (InvalidOperation, ValueError, KeyError, TypeError):
                continue
            if lo <= hi:
                candles[dt] = (lo, hi)

    counts = {
        "tick_rows_returned": len(ticks), "parsed_trade_ticks": 0,
        "invalid_or_incomplete_tick_rows": 0,
        "CLOSE": {"overlapping_candle": 0, "tick_price_in_OHLC_range": 0,
                  "tick_price_outside_OHLC_range": 0},
        "START": {"overlapping_candle": 0, "tick_price_in_OHLC_range": 0,
                  "tick_price_outside_OHLC_range": 0},
        "discriminating_ticks_close_only": 0,
        "discriminating_ticks_start_only": 0,
        "both_conventions_passed": 0,
        "neither_convention_passed": 0,
    }
    for tick in ticks:
        if not isinstance(tick, dict):
            counts["invalid_or_incomplete_tick_rows"] += 1
            continue
        day = str(tick.get("ovsdate") or "").strip()
        clock = str(tick.get("ovstime") or "").strip()
        if not TICK_DATE.fullmatch(day) or not TICK_TIME.fullmatch(clock):
            counts["invalid_or_incomplete_tick_rows"] += 1
            continue
        try:
            dt = datetime.strptime(day + clock, "%Y%m%d%H%M%S")
            p = Decimal(str(tick.get("price")))
            if not p.is_finite() or p <= 0:
                raise ValueError("invalid tick price")
        except (ValueError, TypeError, InvalidOperation):
            counts["invalid_or_incomplete_tick_rows"] += 1
            continue
        counts["parsed_trade_ticks"] += 1
        floor_minute = dt.replace(second=0)
        options = {
            "START": floor_minute,
            "CLOSE": floor_minute + timedelta(minutes=1),
        }
        passing = {}
        for label, stamp in options.items():
            candle = candles.get(stamp)
            if candle is None:
                passing[label] = False
                continue
            counts[label]["overlapping_candle"] += 1
            if candle[0] <= p <= candle[1]:
                counts[label]["tick_price_in_OHLC_range"] += 1
                passing[label] = True
            else:
                counts[label]["tick_price_outside_OHLC_range"] += 1
                passing[label] = False
        if passing["CLOSE"] and passing["START"]:
            counts["both_conventions_passed"] += 1
        elif passing["CLOSE"]:
            counts["discriminating_ticks_close_only"] += 1
        elif passing["START"]:
            counts["discriminating_ticks_start_only"] += 1
        else:
            counts["neither_convention_passed"] += 1

    close_count = counts["discriminating_ticks_close_only"]
    start_count = counts["discriminating_ticks_start_only"]
    if close_count > 0 and start_count == 0:
        label = "CLOSE_FAVORED_TICK_EVIDENCE_NOT_OFFICIAL"
    elif start_count > 0 and close_count == 0:
        label = "START_FAVORED_TICK_EVIDENCE_NOT_OFFICIAL"
    elif start_count > 0 and close_count > 0:
        label = "CONFLICTING_TICK_EVIDENCE"
    else:
        label = "INSUFFICIENT_DISCRIMINATING_TICKS"
    counts["comparison_result"] = label
    counts["OHLC_range_match_is_not_full_minute_reconstruction"] = True
    counts["tick_trade_time_zone_independently_verified"] = False
    counts["bar_close_semantics_independently_verified"] = False
    return counts


def readonly_tick_probe(symbol: str = "MNQZ26", *, tick_gubun: str = "0",
                        client: httpx.Client | None = None,
                        credentials=read_demo_credentials, sleep=time.sleep) -> dict:
    """One OAuth + 1 chart TR + 1 tick TR, bounded, with sanitized aggregate output."""
    if not CONTRACT.fullmatch(symbol):
        raise ValueError("INVALID_HISTORY_CONTRACT")
    if tick_gubun not in ("0", "1", "2"):
        raise ValueError("INVALID_TICK_QUERY_CATEGORY")
    own = client is None
    if own:
        client = httpx.Client(timeout=15, follow_redirects=False)
    try:
        key, secret = credentials()
        token = _oauth(client, key, secret)
        page = fetch_page(client, token, symbol, None, "", 40)
        sleep(1.1)
        res = client.post(
            MASTER_URL,
            headers={"authorization": "Bearer " + token,
                     "content-type": "application/json; charset=UTF-8",
                     "tr_cd": "o3116", "tr_cont": "N", "tr_cont_key": ""},
            json={"o3116InBlock": {
                "gubun": tick_gubun, "shcode": symbol,
                "readcnt": 1000, "cts_seq": 0}},
        )
        if res.status_code != 200:
            return {"status": "TICK_HTTP_REJECTED", "http_status": res.status_code,
                    "tick_gubun_enum_verified": False,
                    "orders_or_account_requests_sent": 0,
                    "research_ready": False}
        data = res.json()
        if not isinstance(data, dict) or str(data.get("rsp_cd", "")).strip() not in (
            "0", "0000", "00000"
        ):
            return {"status": "TICK_API_REJECTED", "tick_gubun_enum_verified": False,
                    "orders_or_account_requests_sent": 0, "research_ready": False}
        block = data.get("o3116OutBlock1")
        if not isinstance(block, list):
            return {"status": "TICK_RESPONSE_SCHEMA_UNRECOGNIZED",
                    "orders_or_account_requests_sent": 0, "research_ready": False}
        result = compare_ticks_to_candles(page["rows"], block)
        return {
            "status": "OBSERVATIONAL_TICK_CANDLE_COMPARISON",
            "contract_requested": symbol,
            "chart_bars_sampled": len(page["rows"]),
            "tick_gubun_enum_verified": False,
            "provider_timediff_uninterpreted": page["provider_timediff"],
            "tick_field_catalogue": LS_TICK_SCHEMA_REFERENCE,
            "tick_candle_evidence": result,
            "research_ready": False,
            "LS_zone_verified": False,
            "LS_bar_close_semantics_verified": False,
            "orders_or_account_requests_sent": 0,
        }
    except (HistoryError, httpx.RequestError, ValueError) as exc:
        # Never expose raw exceptions, authentication payloads or responses.
        safe = (str(exc) if isinstance(exc, HistoryError) else
                "TICK_TRANSPORT_OR_PARSER_ERROR")
        if safe not in {
            "MISSING_DEMO_CREDENTIALS", "DEMO_AUTH_FAILED", "DEMO_TOKEN_MISSING",
            "CHART_HTTP_ERROR", "BROKER_REJECTED_CHART",
            "CHART_CONTRACT_MISMATCH", "CHART_TRANSPORT_OR_JSON_ERROR",
            "INVALID_CHART_ROWS", "INVALID_CHART_ROW",
            "INCONSISTENT_OHLC", "MNQ_TICK_ALIGNMENT_FAILED",
            "INVALID_PROVIDER_TIMEDIFF", "CONTINUATION_CURSOR_REQUIRED",
        }:
            safe = "TICK_DIAGNOSTIC_STOPPED_SAFELY"
        return {"status": "STOPPED_SAFELY", "reason": safe,
                "orders_or_account_requests_sent": 0, "research_ready": False}
    finally:
        if own:
            client.close()
