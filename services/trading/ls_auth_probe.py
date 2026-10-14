"""Read-only LS Open API OAuth connectivity probe (no account or order calls).

The endpoint is the official LS OPEN API OAuth endpoint. OAuth success alone
DOES NOT establish that the keys are demo-only or support MNQ simulation.
Never paste keys or tokens into chat, issues, screenshots or source code.
"""
from __future__ import annotations

from getpass import getpass
import json
import os
import sys

import httpx

TOKEN_URL = "https://openapi.ls-sec.co.kr:8080/oauth2/token"


def probe_oauth(appkey: str, secret: str, client: httpx.Client | None = None) -> dict:
    if not appkey or not secret:
        return {"ok": False, "stage": "input", "reason": "MISSING_CREDENTIALS"}
    owned = client is None
    client = client or httpx.Client(timeout=12.0, follow_redirects=False)
    try:
        response = client.post(
            TOKEN_URL,
            data={
                "grant_type": "client_credentials",
                "appkey": appkey,
                "appsecretkey": secret,
                "scope": "oob",
            },
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        if response.status_code != 200:
            return {"ok": False, "stage": "oauth", "http_status": response.status_code,
                    "reason": "TOKEN_REJECTED_OR_API_UNAVAILABLE"}
        try:
            payload = response.json()
        except ValueError:
            return {"ok": False, "stage": "oauth", "reason": "INVALID_SERVER_JSON"}
        if not isinstance(payload, dict) or not payload.get("access_token"):
            return {"ok": False, "stage": "oauth", "reason": "TOKEN_MISSING"}
        return {"ok": True, "stage": "oauth", "token_received": True,
                "expires_in_seconds": payload.get("expires_in"),
                "simulation_verified": False, "mnq_permission_verified": False,
                "order_permission_verified": False}
    except httpx.RequestError:
        return {"ok": False, "stage": "network", "reason": "CONNECTION_FAILED"}
    finally:
        if owned:
            client.close()


def main() -> int:
    print("LS 모의투자 키 인증 확인 (조회 전용; 주문/계좌 호출 없음)")
    print("App Key/Secret은 화면에 표시하지 않습니다. 반드시 모의투자용 키를 입력하세요.")
    appkey = os.getenv("LS_DEMO_APP_KEY") or getpass("모의투자 App Key: ")
    secret = os.getenv("LS_DEMO_APP_SECRET") or getpass("모의투자 App Secret: ")
    result = probe_oauth(appkey, secret)
    print(json.dumps(result, ensure_ascii=False))
    if result["ok"]:
        print("OAuth 연결만 확인됨. MNQ 모의시세/주문 권한은 별도 검증해야 합니다.")
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
