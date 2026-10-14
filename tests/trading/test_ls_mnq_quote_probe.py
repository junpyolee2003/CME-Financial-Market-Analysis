"""Offline-only tests for read-only MNQ price lookup."""
import httpx
from services.trading.ls_mnq_quote_probe import (
    probe_mnq_quote, MASTER_URL, TOKEN_URL
)


def test_success_returns_whitelisted_quote_and_no_credentials():
    calls = []

    def handler(request):
        calls.append(request)
        if request.url == TOKEN_URL:
            return httpx.Response(200, json={"access_token": "TOP_SECRET_ACCESS_TOKEN"})
        assert request.url == MASTER_URL
        assert request.headers["tr_cd"] == "o3105"
        assert request.content == b'{"o3105InBlock":{"symbol":"MNQZ26"}}'
        return httpx.Response(200, json={
            "rsp_cd": "00000",
            "o3105OutBlock": {
                "Symbol": "MNQZ26", "TrdP": "24510.25", "OvsDate": "20261014",
                "TrdTm": "101500", "KorDate": "20261015", "RcvTm": "001500",
                "ExchCd": "CME", "extra_sensitive_account_field": "DO_NOT_SHOW",
            },
        })

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result = probe_mnq_quote("demo-app-key", "demo-secret", client=client)
    assert result["ok"] is True
    assert result["last_trade_price"] == 24510.25
    assert result["real_time_verified"] is False
    assert result["order_permission_verified"] is False
    assert len(calls) == 2
    assert all("order" not in str(c.url) for c in calls)
    assert "TOP_SECRET_ACCESS_TOKEN" not in str(result)
    assert "DO_NOT_SHOW" not in str(result)
    assert "demo-secret" not in str(result)


def test_missing_price_and_wrong_contract_are_not_tradable():
    def handler(request):
        if request.url == TOKEN_URL:
            return httpx.Response(200, json={"access_token": "token"})
        return httpx.Response(200, json={
            "rsp_cd": "00000",
            "o3105OutBlock": {"Symbol": "MNQZ26", "TrdP": "0"},
        })
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result = probe_mnq_quote("k", "s", client=client)
    assert result["ok"] and not result["quote_snapshot_received"]
    assert result["last_trade_price"] is None

    def mismatch(request):
        if request.url == TOKEN_URL:
            return httpx.Response(200, json={"access_token": "token"})
        return httpx.Response(200, json={
            "rsp_cd": "00000",
            "o3105OutBlock": {"Symbol": "NQZ26", "TrdP": "24500"},
        })
    with httpx.Client(transport=httpx.MockTransport(mismatch)) as client:
        result = probe_mnq_quote("k", "s", client=client)
    assert result["reason"] == "CONTRACT_MISMATCH"


def test_rejected_market_request():
    def handler(request):
        if request.url == TOKEN_URL:
            return httpx.Response(200, json={"access_token": "token"})
        return httpx.Response(200, json={"rsp_cd": "99999", "rsp_msg": "sensitive details"})
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result = probe_mnq_quote("k", "s", client=client)
    assert not result["ok"]
    assert result["broker_response_code"] == "99999"
    assert "sensitive details" not in str(result)


def test_never_call_network_with_invalid_or_missing_input():
    assert probe_mnq_quote("", "")["reason"] == "MISSING_DEMO_CREDENTIALS"
    assert probe_mnq_quote("k", "s", symbol="../MNQ")["reason"] == "INVALID_MNQ_CONTRACT"
