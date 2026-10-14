import httpx

from services.trading.ls_auth_probe import TOKEN_URL, probe_oauth


def transport(status=200, body=None):
    def handler(request):
        assert request.url == TOKEN_URL
        assert request.method == "POST"
        assert b"appkey=key" in request.content
        return httpx.Response(status, json=body if body is not None else {"access_token": "do-not-print", "expires_in": 86400})
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_probe_only_returns_non_sensitive_status():
    with transport() as client:
        result = probe_oauth("key", "secret", client)
    assert result["ok"] and result["token_received"]
    assert result["simulation_verified"] is False
    assert "do-not-print" not in str(result)
    assert "secret" not in str(result)


def test_probe_network_or_rejected_credentials_fail_closed():
    with transport(status=401) as client:
        assert probe_oauth("key", "secret", client)["ok"] is False
    assert probe_oauth("", "")["reason"] == "MISSING_CREDENTIALS"
