"""Offline mocks. No network or brokerage credentials needed."""
import httpx

from services.trading.ls_mnq_probe import (
    MASTER_REQUEST, MASTER_URL, TOKEN_URL, probe_mnq_master
)


def _client(*, symbols=None, master_status=200, rsp_cd="00000"):
    calls = []
    def handle(request):
        calls.append(request)
        if request.url == TOKEN_URL:
            assert request.method == "POST"
            return httpx.Response(200, json={"access_token": "SECRET_TEST_TOKEN"})
        assert request.url == MASTER_URL
        assert request.method == "POST"
        assert request.headers["tr_cd"] == "o3101"
        assert "SECRET_TEST_TOKEN" in request.headers["authorization"]
        assert request.headers["content-type"].startswith("application/json")
        assert request.read() == b'{"o3101InBlock":{"gubun":"1"}}'
        if master_status != 200:
            return httpx.Response(master_status, json={})
        rows = [{"Symbol": item} for item in (symbols or [])]
        return httpx.Response(200, json={
            "rsp_cd": rsp_cd,
            "o3101OutBlock1": rows,
        })
    return httpx.Client(transport=httpx.MockTransport(handle)), calls


def test_o3101_mnq_detected_no_order_request():
    client, calls = _client(symbols=["HSIV26", "MNQZ26", "MNQH27"])
    with client:
        result = probe_mnq_master("demo_key", "demo_secret", client)
    assert result["ok"]
    assert result["mnq_listed_in_master"]
    assert result["mnq_symbols"] == ["MNQZ26", "MNQH27"]
    assert result["simulation_account_verified"] is False
    assert result["order_permission_verified"] is False
    assert len(calls) == 2
    assert all("/order" not in str(c.url) for c in calls)
    assert "SECRET_TEST_TOKEN" not in str(result)
    assert "demo_secret" not in str(result)


def test_o3101_hkex_only_is_not_reported_as_mnq_enabled():
    client, _ = _client(symbols=["HSIV26", "MCHV26"])
    with client:
        result = probe_mnq_master("key", "secret", client)
    assert result["ok"]
    assert not result["mnq_listed_in_master"]
    assert result["master_records"] == 2


def test_master_rejection_and_http_error_fail_closed():
    client, _ = _client(rsp_cd="99999")
    with client:
        result = probe_mnq_master("key", "secret", client)
    assert result["reason"] == "BROKER_REJECTED_TR"
    assert result["broker_response_code"] == "99999"
    client2, _ = _client(master_status=403)
    with client2:
        result2 = probe_mnq_master("key", "secret", client2)
    assert result2["stage"] == "master"
    assert result2["http_status"] == 403


def test_missing_credentials_never_contact_provider():
    assert probe_mnq_master("", "")["reason"] == "MISSING_DEMO_CREDENTIALS"
