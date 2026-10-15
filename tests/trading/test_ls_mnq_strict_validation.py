"""LS independent market-clock evidence must stay read-only/fail-closed."""
from datetime import datetime, timedelta
import json

import httpx

from services.trading.ls_mnq_strict_validation import (
    completed_tick_evidence, quote_clock_evidence, readonly_multi_page_evidence,
    chart_vs_trade_clock_evidence,
)


def bar(clock, hi="30000.25", lo="30000.00"):
    return {"local_date": "20261015", "local_time": clock,
            "high": hi, "low": lo}


def tick(clock, p="30000.25"):
    return {"ovsdate": "20261015", "ovstime": clock, "price": p,
            "cvolume": "1"}


def test_exchange_vs_kst_clocks_observe_oct_cdt_offset_without_claiming_dst():
    evidence = quote_clock_evidence({
        "OvsDate": "20261015", "TrdTm": "030000",
        "KorDate": "20261015", "RcvTm": "170003",
    }, "-14")
    assert evidence["status"] == "OBSERVED_TWO_PROVIDER_CLOKS"
    assert evidence["exchange_minus_korea_minutes"] == -840
    assert evidence["expected_exchange_minus_korea_minutes_if_chicago"] == -840
    assert evidence["within_three_minutes_if_chicago_and_seoul"] is True
    assert evidence["timediff_matches_observed_exchange_minus_korea_hours"] is True
    assert evidence["LS_provider_timezone_verified"] is False
    assert evidence["LS_bar_label_verified"] is False
    assert evidence["LS_timediff_definition_officially_verified"] is False


def test_filter_current_ticks_and_boundaries_leaves_no_false_proof():
    rows = [bar(f"03{i:02}00") for i in range(0, 10)]
    ticks = [tick("030330"), tick("030959"), tick("030900")]
    x = completed_tick_evidence(rows, ticks)
    assert x["eligible_older_ticks"] == 1
    assert x["recent_or_boundary_ticks_excluded"] == 2
    assert x["status"] == "INSUFFICIENT_OLDER_COMPLETED_MINUTES"
    assert x["bar_label_verified"] is False


def test_complete_old_windows_can_support_without_auto_approval():
    base = datetime.strptime("20261015030000", "%Y%m%d%H%M%S")
    bars = []
    ticks = []
    for minute in range(8):
        d = base + timedelta(minutes=minute)
        bars.append(bar(d.strftime("%H%M%S"), hi="30000.00"))
        ticks.extend([tick((d+timedelta(seconds=15+j)).strftime("%H%M%S"),
                           "30000.25") for j in range(4)])
        # Candle price in next completed label is consistent with tick.
        bars.append(bar((d+timedelta(minutes=1)).strftime("%H%M%S"),
                        hi="30000.25"))
    # Explicit, sparse divergent ranges so completed ticks discriminate.
    bars = [bar((base+timedelta(minutes=i)).strftime("%H%M%S"),
                hi="30000.25" if i%2 else "30000.00") for i in range(9)]
    ticks = []
    for i in (0,2,4,6):
        stamp = base + timedelta(minutes=i)
        ticks.extend([tick((stamp+timedelta(seconds=j+1)).strftime("%H%M%S"),
                          "30000.25") for j in range(10)])
    # Adds newest minute far ahead so older tick windows are safely complete
    ticks.append(tick("031200", "30000.00"))
    e = completed_tick_evidence(bars, ticks)
    assert e["eligible_distinct_tick_minutes"] == 4
    assert e["start_only_prices"] == 0
    assert e["close_only_prices"] == 40
    assert e["status"] == "CLOSE_LABEL_SUPPORTED_BY_COMPLETED_TICKS_NOT_CERTIFIED"
    assert e["research_ready"] is False


def test_multi_page_request_strict_market_whitelist_and_no_raw_prices():
    calls=[]
    def route(req):
        tr=req.headers.get("tr_cd")
        calls.append(tr)
        assert "/order" not in str(req.url) and "/accno" not in str(req.url)
        if "oauth" in str(req.url):
            return httpx.Response(200,json={"access_token":"SENSITIVE_TOKEN"})
        if tr=="o3103":
            candles=[{"date":"20261015","time":f"03{i:02}00",
                      "open":"30000","high":"30000.25","low":"30000",
                      "close":"30000","volume":"1"} for i in range(15)]
            return httpx.Response(200,json={
                "rsp_cd":"00000", "o3103OutBlock":{
                    "shcode":"MNQZ26","cts_date":"","cts_time":"",
                    "timediff":"-14"},"o3103OutBlock1":candles})
        if tr=="o3105":
            return httpx.Response(200,json={"rsp_cd":"00000",
                "o3105OutBlock":{"Symbol":"MNQZ26","OvsDate":"20261015",
                    "TrdTm":"030000","KorDate":"20261015","RcvTm":"170000"}})
        if tr=="o3116":
            info=json.loads(req.content)["o3116InBlock"]
            assert info["gubun"]=="0"
            cursor=info["cts_seq"]
            assert cursor in (0, 99)
            if cursor==0:
                return httpx.Response(200,json={"rsp_cd":"00000",
                    "o3116OutBlock":{"cts_seq":99},
                    "o3116OutBlock1":[tick("030115")]})
            return httpx.Response(200,json={"rsp_cd":"00000",
                "o3116OutBlock":{"cts_seq":0},
                "o3116OutBlock1":[tick("030215")]})
        raise AssertionError("UNKNOWN_TR")
    sleeps=[]
    with httpx.Client(transport=httpx.MockTransport(route)) as cli:
        got=readonly_multi_page_evidence(
            max_tick_pages=4,client=cli,credentials=lambda:("API_KEY","SECRET"),
            sleep=sleeps.append)
    assert calls == [None,"o3103","o3105","o3116","o3116"]
    assert got["status"]=="BOUNDED_READ_ONLY_MARKET_EVIDENCE"
    assert got["tick_pages_processed"]==2
    assert got["tick_total_rows_received"]==2
    assert got["clock_evidence"]["exchange_minus_korea_minutes"]==-840
    assert got["orders_or_account_TRs_sent"]==0
    assert got["research_ready"] is False
    assert got["completed_tick_evidence"]["status"]=="INSUFFICIENT_OLDER_COMPLETED_MINUTES"
    assert sleeps==[1.1,1.1,1.1]
    for secret in ("SENSITIVE_TOKEN","API_KEY","SECRET","30000.25"):
        assert secret not in str(got)


def test_bad_broker_or_expired_cursor_cannot_enable_training():
    def route(req):
        if "oauth" in str(req.url):
            return httpx.Response(200,json={"access_token":"TOKEN"})
        return httpx.Response(200,json={"rsp_cd":"99999",
                "rsp_msg":"PRIVATE_BROKER_ERROR"})
    with httpx.Client(transport=httpx.MockTransport(route)) as cli:
        v=readonly_multi_page_evidence(
            client=cli,credentials=lambda:("K","S"), sleep=lambda s:None)
    assert v["status"]=="STOPPED_SAFELY"
    assert v["research_ready"] is False
    assert v["execution_permitted"] is False
    assert "PRIVATE_BROKER_ERROR" not in str(v)

def test_chart_trade_clock_detects_one_minute_advance_without_utc_claim():
    rows = [bar("030000"), bar("030100")]
    x = chart_vs_trade_clock_evidence(rows, {
        "OvsDate": "20261015", "TrdTm": "030023",
    })
    assert x["minute_label_minus_trade_minute"] == 1
    assert x["chart_labels_next_minute_while_latest_trade_in_previous_minute"]
    assert x["inference"] == "FORMING_BAR_CLOSE_LABEL_SUPPORTED_NOT_VENDOR_PROOF"
    assert x["bar_label_vendor_verified"] is False


def test_chart_trade_clock_cannot_certify_when_quote_lags():
    x = chart_vs_trade_clock_evidence([bar("032000")], {
        "OvsDate":"20261015","TrdTm":"030023",
    })
    assert x["minute_label_minus_trade_minute"] == 20
    assert x["chart_labels_next_minute_while_latest_trade_in_previous_minute"] is False
    assert x["inference"] == "POTENTIALLY_STALE_OR_DIFFERENT_BAR_SEMANTICS"
