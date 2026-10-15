"""Safety and discrimination tests for DEMO tick/candle timestamp comparison."""
import httpx

from services.trading.ls_mnq_tick_crosscheck import (
    compare_ticks_to_candles, readonly_tick_probe,
)


def _candle(clock, low, high):
    return {
        "local_date": "20261015", "local_time": clock,
        "low": str(low), "high": str(high),
    }


def test_tick_prices_distinguish_close_label_without_promoting_dataset():
    candles = [_candle("023000", "30000", "30000.00"),
               _candle("023100", "30000", "30000.25"),
               _candle("023200", "30000", "30000.50")]
    ticks = [
        {"ovsdate": "20261015", "ovstime": "023030", "price": "30000.25"},
        {"ovsdate": "20261015", "ovstime": "023045", "price": "30000.25"},
    ]
    got = compare_ticks_to_candles(candles, ticks)
    assert got["parsed_trade_ticks"] == 2
    assert got["discriminating_ticks_close_only"] == 2
    assert got["discriminating_ticks_start_only"] == 0
    assert got["comparison_result"] == "CLOSE_FAVORED_TICK_EVIDENCE_NOT_OFFICIAL"
    assert got["bar_close_semantics_independently_verified"] is False
    assert "30000" not in str(got)  # no prices logged


def test_tick_overlap_is_not_false_proof_of_complete_candle():
    got = compare_ticks_to_candles([_candle("023000", 30000, 30001),
                                   _candle("023100", 30000, 30001)], [
        {"ovsdate": "20261015", "ovstime": "023030", "price": "30000.25"},
    ])
    assert got["both_conventions_passed"] == 1
    assert got["comparison_result"] == "INSUFFICIENT_DISCRIMINATING_TICKS"
    assert got["OHLC_range_match_is_not_full_minute_reconstruction"] is True


def test_tick_probe_sends_o3103_and_o3116_only_with_no_sensitive_output():
    calls = []
    def route(req):
        tr = req.headers.get("tr_cd")
        calls.append((tr, str(req.url)))
        assert "/order" not in str(req.url) and "/accno" not in str(req.url)
        if "/oauth" in str(req.url):
            return httpx.Response(200, json={"access_token": "PRIVATE_TOKEN"})
        if tr == "o3103":
            return httpx.Response(200, headers={"tr_cont":"N"}, json={
                "rsp_cd": "00000",
                "o3103OutBlock": {"shcode": "MNQZ26", "timediff": "-14",
                                  "cts_date": "", "cts_time": ""},
                "o3103OutBlock1": [
                    {"date":"20261015","time":"023000", "open":"30000",
                     "high":"30000","low":"30000","close":"30000","volume":"1"},
                    {"date":"20261015","time":"023100", "open":"30000",
                     "high":"30000.25","low":"30000","close":"30000.25","volume":"2"}]})
        if tr == "o3116":
            reqj = __import__("json").loads(req.content)
            assert reqj["o3116InBlock"]["shcode"] == "MNQZ26"
            assert reqj["o3116InBlock"]["readcnt"] == 1000
            return httpx.Response(200,json={
                "rsp_cd": "00000", "o3116OutBlock":{"cts_seq":0},
                "o3116OutBlock1":[
                    {"ovsdate":"20261015", "ovstime":"023045",
                     "price":"30000.25", "cvolume":"2", "volume":"100"}]})
        raise AssertionError("unexpected TR "+str(tr))
    delays = []
    with httpx.Client(transport=httpx.MockTransport(route)) as client:
        got = readonly_tick_probe(
            client=client, credentials=lambda: ("FAKE_DEMO_KEY", "PRIVATE_SECRET"),
            sleep=delays.append)
    assert [x[0] for x in calls] == [None, "o3103", "o3116"]
    assert got["status"] == "OBSERVATIONAL_TICK_CANDLE_COMPARISON"
    assert got["tick_candle_evidence"]["discriminating_ticks_close_only"] == 1
    assert got["research_ready"] is False
    assert got["LS_zone_verified"] is False
    assert got["LS_bar_close_semantics_verified"] is False
    assert got["orders_or_account_requests_sent"] == 0
    assert delays == [1.1]
    for secret in ("FAKE_DEMO_KEY", "PRIVATE_SECRET", "PRIVATE_TOKEN", "30000.25"):
        assert secret not in str(got)


def test_bad_tick_response_rejected_without_raw_dump():
    def route(req):
        if "/oauth" in str(req.url):
            return httpx.Response(200, json={"access_token": "PRIVATE_TOKEN"})
        if req.headers.get("tr_cd") == "o3103":
            return httpx.Response(200, headers={"tr_cont":"N"}, json={
                "rsp_cd": "00000", "o3103OutBlock": {
                    "shcode": "MNQZ26", "cts_date": "", "cts_time": ""},
                "o3103OutBlock1": [
                    {"date":"20261015","time":"023000", "open":"30000",
                     "high":"30000","low":"30000","close":"30000","volume":"1"}]})
        return httpx.Response(200, json={"rsp_cd": "99999", "rsp_msg": "SECRET_RESPONSE"})
    with httpx.Client(transport=httpx.MockTransport(route)) as client:
        got = readonly_tick_probe(client=client, credentials=lambda: ("K","S"),
                                  sleep=lambda _: None)
    assert got["status"] == "TICK_API_REJECTED"
    assert "SECRET_RESPONSE" not in str(got)
    assert got["research_ready"] is False
