"""Offline tests for bundled demo-only diagnostics. No real credentials/network."""
import httpx
import pytest

from services.trading import ls_bulk_diagnostic as diag


def _client(chart=None, account=True, chart_code="00000"):
    requests = []
    def handler(req):
        requests.append(req)
        if req.url == diag.TOKEN_URL:
            return httpx.Response(200, json={"access_token": "SECRET_TOKEN"})
        assert req.method == "POST"
        assert "/order" not in str(req.url)
        if req.headers["tr_cd"] == "o3103":
            return httpx.Response(200, json=chart if chart is not None else {
                "rsp_cd": chart_code,
                "o3103OutBlock": {"shcode": "MNQZ26"},
                "o3103OutBlock1": [
                    {"date": "20261014", "time": "153000",
                     "open": "30000", "high": "30001",
                     "low": "29999", "close": "30000", "volume": "10"}
                ],
            })
        assert req.headers["tr_cd"] in ("CIDBQ03000", "CIDBQ01500")
        return httpx.Response(200, json={"rsp_cd": "00000", req.headers["tr_cd"] + "OutBlock1": {}})
    return httpx.Client(transport=httpx.MockTransport(handler)), requests


def test_account_and_chart_from_one_demo_token(monkeypatch):
    monkeypatch.setattr(diag.time, "sleep", lambda seconds: None)
    client, requests = _client()
    with client:
        token, status = diag._auth(client, "demo-key", "demo-secret")
        assert status["ok"] and token == "SECRET_TOKEN"
        chart = diag.check_mnq_minute_history(client, token)
        account = diag.check_demo_account_read_only(client, token)
    assert chart["history_available"]
    assert chart["bar_count"] == 1
    assert chart["contract_match"]
    assert not chart["valid_for_live_execution"]
    assert account["CIDBQ03000"]["recognized_output_block"]
    assert not account["CIDBQ03000"]["verified_simulation_account"]
    assert len(requests) == 4
    assert "SECRET_TOKEN" not in str(chart) + str(account)
    assert "demo-secret" not in str(chart) + str(account)


def test_wrong_contract_does_not_validate_history():
    client, _ = _client(chart={
        "rsp_cd": "00000",
        "o3103OutBlock": {"shcode": "NQZ26"},
        "o3103OutBlock1": [{"date": "20261015", "time": "023000"}],
    })
    with client:
        out = diag.check_mnq_minute_history(client, "fake-token")
    assert out["contract_match"] is False
    assert out["history_available"] is False


def test_rejected_chart_never_prints_raw_response():
    client, _ = _client(chart={"rsp_cd": "99999", "rsp_msg": "secret details", "account": "9999"})
    with client:
        out = diag.check_mnq_minute_history(client, "token")
    assert not out["ok"]
    assert out["broker_code"] == "99999"
    assert "secret" not in str(out)
    assert "9999" not in str(out)


def test_order_endpoint_disallowed():
    client, _ = _client()
    with client, pytest.raises(ValueError, match="UNSAFE_OR_UNKNOWN_TR"):
        diag._post_tr(client, "token", "/overseas-futureoption/order", "CIDBT00100", {})


def test_failure_categories_are_safe():
    assert diag.classify(TimeoutError("token confidential")) == "TIMEOUT"
    assert diag.classify(ConnectionRefusedError("secret")) == "TCP_REFUSED"
    assert diag.classify(OSError("sensitive-url")) == "NETWORK_ERROR"


def test_one_command_report_without_credentials(monkeypatch):
    monkeypatch.setattr(diag, "read_demo_credentials", lambda: ("key", "secret"))
    monkeypatch.setattr(diag, "check_demo_websocket_transport", lambda: {
        "tcp": True, "tls": True, "handshake_http_status": 101,
    })
    monkeypatch.setattr(diag.time, "sleep", lambda secs: None)
    def make_client(*args, **kwargs):
        client, _ = _client()
        return client
    monkeypatch.setattr(diag.httpx, "Client", make_client)
    result = diag.run_diagnostic()
    assert result["oauth"]["ok"]
    assert result["mnq_1m_history"]["history_available"]
    assert result["next_action"] == "MARKET_DATA_DIAGNOSTICS_PASSED_ACCOUNT_AND_STREAM_NOT_YET_VERIFIED"
    assert result["trading_enabled"] is False
    assert "SECRET_TOKEN" not in str(result)
    assert "demo-secret" not in str(result)


def test_tcp_unavailable_still_reported(monkeypatch):
    monkeypatch.setattr(diag, "read_demo_credentials", lambda: ("", ""))
    monkeypatch.setattr(diag, "check_demo_websocket_transport", lambda: {
        "tcp": False, "tls": False, "handshake_http_status": None,
    })
    with httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(500))) as client:
        monkeypatch.setattr(diag.httpx, "Client", lambda **kwargs: client)
        report = diag.run_diagnostic()
    assert report["next_action"] == "DEMO_PORT_UNREACHABLE"
    assert report["oauth"]["reason"] == "MISSING_DEMO_CREDENTIALS"
