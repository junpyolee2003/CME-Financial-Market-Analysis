"""One-shot LS DEMO read-only diagnostics: transport, chart, and account TRs.

NO ORDERS. Never accesses /order, production WebSocket port 9443, or
LS_APP_KEY/LS_FUTURES_APP_KEY. Does not print credentials, tokens, raw
response bodies or account numbers. Intended for *one* manual diagnosis,
not for use as an execution-grade market-data feed.
"""
from __future__ import annotations

import asyncio
import base64
from datetime import datetime, timedelta, timezone
import json
import os
import socket
import ssl
import time

import httpx

from .ls_auth_probe import TOKEN_URL, read_demo_credentials
from .ls_mnq_ws_probe import observe_ovc

HOST = "openapi.ls-sec.co.kr"
DEMO_PORT = 29443
REST_BASE = "https://openapi.ls-sec.co.kr:8080"
WS_PATH = "/websocket"
SYMBOL = "MNQZ26"


def classify(exc: BaseException) -> str:
    """Return a fixed category; raw exceptions can reveal secrets/proxy data."""
    if isinstance(exc, socket.gaierror):
        return "DNS_FAILED"
    if isinstance(exc, ssl.SSLCertVerificationError):
        return "CERTIFICATE_VERIFICATION_FAILED"
    if isinstance(exc, ssl.SSLError):
        return "TLS_HANDSHAKE_FAILED"
    if isinstance(exc, TimeoutError):
        return "TIMEOUT"
    if isinstance(exc, ConnectionRefusedError):
        return "TCP_REFUSED"
    if isinstance(exc, OSError):
        return "NETWORK_ERROR"
    return "UNEXPECTED_ERROR"


def check_demo_websocket_transport(timeout: float = 6.0) -> dict:
    """TCP, certificate-verifying TLS and raw HTTP 101 upgrade on demo port.

    Unauthenticated HTTP Upgrade: deliberately does not transmit OAuth or
    subscribe to any feed. A 101 means only that an upgrade is available.
    """
    result = {"tcp": False, "tls": False, "handshake_http_status": None,
              "websocket_upgrade": False, "websocket_path": WS_PATH}
    raw_socket = None
    tls_socket = None
    stage = "tcp"
    try:
        raw_socket = socket.create_connection((HOST, DEMO_PORT), timeout=timeout)
        raw_socket.settimeout(timeout)
        result["tcp"] = True
        stage = "tls"
        tls_socket = ssl.create_default_context().wrap_socket(raw_socket, server_hostname=HOST)
        raw_socket = None
        tls_socket.settimeout(timeout)
        result["tls"] = True
        stage = "websocket_upgrade"
        nonce = base64.b64encode(os.urandom(16)).decode("ascii")
        request = (
            f"GET {WS_PATH} HTTP/1.1\r\n"
            f"Host: {HOST}:{DEMO_PORT}\r\n"
            "Upgrade: websocket\r\nConnection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {nonce}\r\n"
            "Sec-WebSocket-Version: 13\r\nUser-Agent: mnq-demo-readonly-diagnostic\r\n\r\n"
        ).encode("ascii")
        tls_socket.sendall(request)
        buffer = b""
        while b"\r\n" not in buffer and len(buffer) < 512:
            chunk = tls_socket.recv(128)
            if not chunk:
                break
            buffer += chunk
        if buffer.startswith(b"HTTP/1."):
            first = buffer.split(b"\r\n", 1)[0].split(b" ")
            if len(first) >= 2 and len(first[1]) == 3 and first[1].isdigit():
                result["handshake_http_status"] = int(first[1])
                result["websocket_upgrade"] = int(first[1]) == 101
        result["stage"] = stage
        result["status"] = "HTTP_RESPONSE" if result["handshake_http_status"] else "NO_HTTP_RESPONSE"
    except (OSError, ValueError, TimeoutError) as exc:
        result["stage"] = stage
        result["status"] = classify(exc)
    finally:
        if tls_socket is not None:
            tls_socket.close()
        if raw_socket is not None:
            raw_socket.close()
    return result


def _auth(client: httpx.Client, key: str, secret: str) -> tuple[str | None, dict]:
    if not key or not secret:
        return None, {"ok": False, "reason": "MISSING_DEMO_CREDENTIALS"}
    try:
        response = client.post(
            TOKEN_URL,
            data={"grant_type": "client_credentials", "appkey": key,
                  "appsecretkey": secret, "scope": "oob"},
            headers={"content-type": "application/x-www-form-urlencoded"},
        )
        if response.status_code != 200:
            return None, {"ok": False, "http_status": response.status_code}
        parsed = response.json()
        token = parsed.get("access_token") if isinstance(parsed, dict) else None
        if not isinstance(token, str) or not token:
            return None, {"ok": False, "reason": "MISSING_ACCESS_TOKEN"}
        return token, {"ok": True}
    except (httpx.RequestError, ValueError):
        return None, {"ok": False, "reason": "AUTH_REQUEST_FAILED"}


def _post_tr(client: httpx.Client, token: str, path: str, tr: str, body: dict) -> tuple[dict | None, dict]:
    """Whitelisted endpoints only; never print broker error messages or account data."""
    if (path, tr) not in {
        ("/overseas-futureoption/chart", "o3103"),
        ("/overseas-futureoption/accno", "CIDBQ03000"),
        ("/overseas-futureoption/accno", "CIDBQ01500"),
    }:
        raise ValueError("UNSAFE_OR_UNKNOWN_TR")
    try:
        res = client.post(
            REST_BASE + path,
            headers={"authorization": "Bearer " + token,
                     "content-type": "application/json; charset=UTF-8",
                     "tr_cd": tr, "tr_cont": "N", "tr_cont_key": ""},
            json=body,
        )
        status = {"http_status": res.status_code, "ok": False}
        if res.status_code != 200:
            return None, status
        parsed = res.json()
        if not isinstance(parsed, dict):
            return None, {**status, "reason": "INVALID_RESPONSE"}
        code = parsed.get("rsp_cd")
        if code is not None:
            sanitized = "".join(ch for ch in str(code) if ch.isalnum() or ch in "_-")[:16]
            status["broker_code"] = sanitized
            if sanitized not in {"0", "0000", "00000"}:
                return None, status
        status["ok"] = True
        return parsed, status
    except (httpx.RequestError, ValueError):
        return None, {"ok": False, "reason": "REQUEST_ERROR"}


def check_mnq_minute_history(client: httpx.Client, token: str) -> dict:
    payload, status = _post_tr(client, token, "/overseas-futureoption/chart", "o3103", {
        "o3103InBlock": {"shcode": SYMBOL, "ncnt": 1, "readcnt": 180,
                        "cts_date": "", "cts_time": ""}
    })
    if payload is None:
        return status
    head = payload.get("o3103OutBlock")
    rows = payload.get("o3103OutBlock1")
    if not isinstance(head, dict) or not isinstance(rows, list):
        return {**status, "ok": False, "reason": "MISSING_CHART_BLOCKS"}
    actual_symbol = str(head.get("shcode") or "").strip().upper()
    status.update({"contract_match": actual_symbol == SYMBOL,
                   "bar_count": len(rows), "history_available": bool(rows) and actual_symbol == SYMBOL})
    if rows:
        dates = sorted(str(row.get("date") or "") + str(row.get("time") or "")
                       for row in rows if isinstance(row, dict))
        status["first_bar_exchange_time"] = dates[0] if dates else None
        status["last_bar_exchange_time"] = dates[-1] if dates else None
        status["first_and_last_unverified_freshness"] = True
    status["valid_for_live_execution"] = False
    return status


def check_demo_account_read_only(client: httpx.Client, token: str) -> dict:
    """Never print account numbers, balances or open positions.

    An accepted account TR supports the credential entitlement, but the
    actual account identity and paper mode still require broker verification.
    """
    results = {}
    # Official 2026-10-12 LS API schema requires non-empty account TR blocks.
    # Diagnostic sends no account number/password and never stores raw balances.
    korea_date = datetime.now(timezone(timedelta(hours=9))).strftime("%Y%m%d")
    blocks = {
        "CIDBQ03000": {"RecCnt": 1, "AcntTpCode": "1", "TrdDt": korea_date},
        "CIDBQ01500": {"RecCnt": 1, "AcntTpCode": "1", "QryDt": korea_date, "BalTpCode": "1"},
    }
    for tr in ("CIDBQ03000", "CIDBQ01500"):
        payload, status = _post_tr(
            client, token, "/overseas-futureoption/accno", tr,
            {tr + "InBlock1": blocks[tr]},
        )
        status["recognized_output_block"] = (
            isinstance(payload, dict)
            and any(name.lower().startswith(tr.lower() + "outblock") for name in payload)
        )
        status["verified_simulation_account"] = False
        results[tr] = status
        time.sleep(1.1)
    return results


def run_diagnostic() -> dict:
    key, secret = read_demo_credentials()
    result = {
        "purpose": "DEMO_READ_ONLY_DIAGNOSTIC",
        "as_of_utc": datetime.now(timezone.utc).isoformat(),
        "trading_enabled": False,
        "live_order_permission_verified": False,
        "websocket": check_demo_websocket_transport(),
    }
    with httpx.Client(timeout=10.0, follow_redirects=False) as client:
        token, auth_status = _auth(client, key, secret)
        result["oauth"] = auth_status
        if token is None:
            result["mnq_1m_history"] = {"ok": False, "reason": "SKIPPED_NO_TOKEN"}
            result["account_read_only"] = {"ok": False, "reason": "SKIPPED_NO_TOKEN"}
        else:
            result["mnq_1m_history"] = check_mnq_minute_history(client, token)
            result["account_read_only"] = check_demo_account_read_only(client, token)
    # One bounded authenticated OVC observation using demo OAuth token.
    # No subscription/order outside OVC and no reconnect loop.
    if token is not None and result["websocket"].get("tls"):
        result["ovc_demo"] = asyncio.run(observe_ovc(token, SYMBOL, duration_seconds=12))
    else:
        result["ovc_demo"] = {"ok": False, "reason": "SKIPPED_TLS_OR_TOKEN_UNAVAILABLE",
                              "execution_enabled": False}
    transport = result["websocket"]
    if not transport["tcp"]:
        result["next_action"] = "DEMO_PORT_UNREACHABLE"
    elif not transport["tls"]:
        result["next_action"] = "DEMO_TLS_FAILED_CONFIRM_PROVIDER_AND_NETWORK"
    elif transport["handshake_http_status"] != 101:
        result["next_action"] = "DEMO_WEBSOCKET_UPGRADE_NOT_CONFIRMED"
    elif not result["mnq_1m_history"].get("history_available"):
        result["next_action"] = "CHECK_MNQ_HISTORY_ENTITLEMENT"
    elif not result["ovc_demo"].get("quote_stream_observed", False):
        result["next_action"] = "CHECK_DEMO_OVC_SUBSCRIPTION_OR_EXCHANGE_HOURS"
    elif not all(v.get("ok", False) for v in result["account_read_only"].values()):
        result["next_action"] = "CHECK_ACCOUNT_TR_REJECTION_AFTER_SCHEMA_FIX"
    else:
        result["next_action"] = "READ_ONLY_DIAGNOSTICS_PASSED_EXECUTION_REMAINS_DISABLED"
    return result


def main() -> int:
    print("LS증권 MNQ 통합 진단 V2 — 최신 WebSocket 경로·계좌 필드·OVC 구독 (주문 없음)")
    result = run_diagnostic()
    print(json.dumps(result, ensure_ascii=False, indent=2))
    print("이 결과는 매매 활성화 허가가 아닙니다. 출력에는 계좌번호·키·토큰·금액이 포함되지 않습니다.")
    return 0 if result["oauth"]["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
