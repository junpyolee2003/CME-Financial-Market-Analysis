"""Read-only LS DEMO overseas futures OVC streaming diagnostic.

Only the demo WebSocket endpoint (port 29443) is used; production socket
(9443) is never accessed. The script never transmits orders, account
requests, or secret values to stdout. The bounded observation is *not* a
24/7 feed certification, and never enables any execution gate.
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import json
import re
import socket
import ssl
from math import isfinite
from zoneinfo import ZoneInfo

import httpx
import websockets

from .ls_auth_probe import TOKEN_URL, read_demo_credentials
from .ls_mnq_quote_probe import VALID_MNQ

DEMO_WS_URL = "wss://openapi.ls-sec.co.kr:29443/websocket"
KST = ZoneInfo("Asia/Seoul")
TR_CODE = "OVC"


def subscription(token: str, contract: str) -> dict:
    if not token or not VALID_MNQ.fullmatch(contract):
        raise ValueError("INVALID_OAUTH_TOKEN_OR_CONTRACT")
    return {
        "header": {"token": token, "tr_type": "3"},
        # LS DEMO OVC requires an 8-character tr_key (right-padded with spaces).
        "body": {"tr_cd": TR_CODE, "tr_key": contract.ljust(8)},
    }


def parse_ovc(message: object, contract: str, now: datetime | None = None) -> dict | None:
    """Parse ONLY a matching OVC trade. Ignore acks/errors/other TRs.

    Treat broker-reported Korea date/time as a local wall-clock time; if
    missing/invalid, do not claim freshness. The connection may have delay.
    """
    if not isinstance(message, dict):
        return None
    head, body = message.get("header"), message.get("body")
    if not isinstance(head, dict) or str(head.get("tr_cd", "")).upper() != TR_CODE:
        return None
    if not isinstance(body, dict) or str(body.get("symbol", "")).upper() != contract:
        return None
    try:
        price = float(body.get("curpr"))
        if not isfinite(price) or price <= 0:
            return None
    except (ValueError, TypeError):
        return None
    raw_date, raw_time = str(body.get("kordate") or ""), str(body.get("kortm") or "")
    event_time_utc = None
    age_seconds = None
    try:
        if len(raw_date) == 8 and len(raw_time) == 6 and raw_date.isdigit() and raw_time.isdigit():
            event_time_utc = datetime.strptime(raw_date + raw_time, "%Y%m%d%H%M%S").replace(tzinfo=KST).astimezone(timezone.utc)
            if now is not None and now.tzinfo is not None:
                age_seconds = round((now - event_time_utc).total_seconds(), 3)
    except ValueError:
        pass
    return {
        "contract": contract,
        "price": price,
        "korea_date": raw_date if raw_date.isdigit() and len(raw_date) == 8 else None,
        "korea_time": raw_time if raw_time.isdigit() and len(raw_time) == 6 else None,
        "timestamp_parseable": event_time_utc is not None,
        "observed_age_seconds": age_seconds,
        "event_timestamp_utc": event_time_utc.isoformat() if event_time_utc else None,
    }


def read_demo_token(key: str, secret: str, client: httpx.Client | None = None, *, on_token=None) -> str | None:
    """Request token without ever returning/logging it in script output."""
    if not key or not secret:
        return None
    own = client is None
    client = client or httpx.Client(timeout=12, follow_redirects=False)
    try:
        response = client.post(
            TOKEN_URL,
            data={"grant_type": "client_credentials", "appkey": key,
                  "appsecretkey": secret, "scope": "oob"},
            headers={"content-type": "application/x-www-form-urlencoded"},
        )
        if response.status_code != 200:
            return None
        data = response.json()
        token = data.get("access_token") if isinstance(data, dict) else None
        if isinstance(token,str) and token and on_token is not None:
            import time
            seconds=data.get('expires_in')
            if isinstance(seconds,str) and seconds.isascii() and seconds.isdigit():seconds=int(seconds)
            if type(seconds) is not int or seconds<=300:return None
            on_token(token,time.time()+seconds)
        return token if isinstance(token, str) and token else None
    except (httpx.HTTPError, ValueError):
        return None
    finally:
        if own:
            client.close()



def classify_connection_error(exc: BaseException, stage: str) -> dict:
    """Return safe, whitelisted diagnostics; never exception message or response body."""
    kind = type(exc).__name__
    if isinstance(exc, socket.gaierror):
        code = "DNS_RESOLUTION_FAILED"
    elif isinstance(exc, ssl.SSLError):
        code = "TLS_HANDSHAKE_FAILED"
    elif isinstance(exc, ConnectionRefusedError):
        code = "TCP_CONNECTION_REFUSED"
    elif isinstance(exc, TimeoutError):
        code = "CONNECT_OR_RECEIVE_TIMEOUT"
    elif isinstance(exc, websockets.exceptions.InvalidStatus):
        code = "WEBSOCKET_HANDSHAKE_REJECTED"
    elif isinstance(exc, websockets.exceptions.ConnectionClosed):
        code = "WEBSOCKET_CLOSED_BY_PEER"
    elif "Proxy" in kind or "proxy" in kind:
        code = "WEBSOCKET_PROXY_ERROR"
    elif isinstance(exc, OSError):
        code = "NETWORK_OR_PORT_UNAVAILABLE"
    else:
        code = "WEBSOCKET_PROTOCOL_ERROR"
    result = {"failure_stage": stage, "failure_code": code, "exception_class": kind}
    response = getattr(exc, "response", None)
    http_status = getattr(response, "status_code", None)
    if isinstance(http_status, int) and 100 <= http_status < 600:
        result["handshake_http_status"] = http_status
    os_errno = getattr(exc, "winerror", None) or getattr(exc, "errno", None)
    if isinstance(os_errno, int):
        result["os_error_number"] = os_errno
    return result


async def observe_ovc(token: str, contract: str = "MNQZ26", duration_seconds: int = 25) -> dict:
    """A finite single connection with no reconnect or outbound order methods."""
    if not VALID_MNQ.fullmatch(contract) or not token:
        return {"ok": False, "stage": "input", "reason": "INVALID_INPUT"}
    if not 1 <= duration_seconds <= 90:
        return {"ok": False, "stage": "input", "reason": "INVALID_DURATION"}
    seen: list[dict] = []
    frames_received = 0
    other_frames = 0
    ack_codes: list[str] = []
    reason = "OBSERVATION_WINDOW_ENDED"
    diagnostics: dict = {}
    connection_stage = "websocket_connect"
    loop = asyncio.get_running_loop()
    end = loop.time() + duration_seconds
    try:
        async with websockets.connect(
            DEMO_WS_URL, open_timeout=20, close_timeout=3, ping_interval=20,
            ping_timeout=10, max_size=256 * 1024, proxy=None
        ) as socket:
            connection_stage = "subscription_send"
            await socket.send(json.dumps(subscription(token, contract)))
            connection_stage = "frame_receive"
            while loop.time() < end and frames_received < 500:
                try:
                    raw = await asyncio.wait_for(socket.recv(), timeout=min(5.0, max(0.01, end - loop.time())))
                except asyncio.TimeoutError:
                    continue
                frames_received += 1
                try:
                    doc = json.loads(raw)
                except (ValueError, TypeError):
                    other_frames += 1
                    continue
                parsed = parse_ovc(doc, contract, datetime.now(timezone.utc))
                if parsed is not None:
                    if len(seen) < 5:
                        seen.append(parsed)
                    elif seen[-1] != parsed:
                        seen[-1] = parsed
                else:
                    other_frames += 1
                    # In LS WebSocket, subscription response codes can be in
                    # header rather than body. Record only sanitized codes.
                    if isinstance(doc, dict):
                        h = doc.get("header") if isinstance(doc.get("header"), dict) else {}
                        b = doc.get("body") if isinstance(doc.get("body"), dict) else {}
                        code = h.get("rsp_cd", b.get("rsp_cd"))
                        if code is not None:
                            safe = re.sub(r"[^0-9A-Za-z_-]", "", str(code))[:16]
                            if safe and safe not in ack_codes:
                                ack_codes.append(safe)
                            if safe not in {"", "0", "0000", "00000"}:
                                reason = "SERVER_REJECTION_OR_SUBSCRIPTION_ERROR"
                                break
    except (OSError, TimeoutError, websockets.exceptions.WebSocketException) as exc:
        reason = "DEMO_WEBSOCKET_CONNECTION_ERROR"
        diagnostics = classify_connection_error(exc, connection_stage)
        if isinstance(exc, websockets.exceptions.ConnectionClosed):
            diagnostics["close_code"] = exc.rcvd.code if exc.rcvd else None
    # Avoid any unbounded raw broker payload, bearer token or account details.
    return {
        "ok": len(seen) > 0,
        "stage": "ovc_demo",
        "contract": contract,
        "demo_endpoint": True,
        "frames_received": frames_received,
        "parsed_trade_samples": seen,
        "other_frames": other_frames,
        "subscription_response_codes": ack_codes,
        "reason": reason,
        "quote_stream_observed": len(seen) > 0,
        "real_time_production_verified": False,
        "simulation_account_verified": False,
        "order_permission_verified": False,
        "execution_enabled": False,
        **diagnostics,
    }


def main() -> int:
    print("MNQZ26 OVC 모의투자 WebSocket 진단 (최대 25초, 계좌조회/주문 없음)")
    key, secret = read_demo_credentials()
    token = read_demo_token(key, secret)
    if token is None:
        print(json.dumps({"ok": False, "stage": "oauth", "reason": "DEMO_TOKEN_UNAVAILABLE"}))
        return 1
    result = asyncio.run(observe_ovc(token))
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

