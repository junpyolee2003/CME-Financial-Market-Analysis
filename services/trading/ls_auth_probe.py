"""Read-only LS Open API OAuth connectivity probe (no account or order calls).

The endpoint is the official LS OPEN API OAuth endpoint. OAuth success alone
DOES NOT establish that the keys are demo-only or support MNQ simulation.
Never paste keys or tokens into chat, issues, screenshots or source code.
"""
from __future__ import annotations

from pathlib import Path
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


def read_demo_credentials(env_path: str | Path = ".env") -> tuple[str, str]:
    """Read only explicitly named *demo* credentials from the local ignored .env.

    Never fall back to LS_APP_KEY or LS_FUTURES_APP_KEY: these may be real-money
    credentials. Process environment takes precedence over the project .env.
    """
    names = {"LS_DEMO_APP_KEY", "LS_DEMO_APP_SECRET"}
    local: dict[str, str] = {}
    path = Path(env_path)
    if path.is_file():
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("#") or "=" not in stripped:
                continue
            key, value = stripped.split("=", 1)
            key, value = key.strip(), value.strip()
            if key not in names:
                continue
            if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
                value = value[1:-1]
            local[key] = value
    return tuple(os.getenv(name) or local.get(name, "") for name in ("LS_DEMO_APP_KEY", "LS_DEMO_APP_SECRET"))


def main() -> int:
    print("LS 모의투자 키 인증 확인 (조회 전용; 주문/계좌 호출 없음)")
    print("로컬 .env의 LS_DEMO_APP_KEY / LS_DEMO_APP_SECRET만 읽습니다. 실거래용 키는 사용하지 않습니다.")
    appkey, secret = read_demo_credentials()
    if not appkey or not secret:
        print(json.dumps({"ok": False, "stage": "input", "reason": "MISSING_DEMO_CREDENTIALS_IN_ENV"}, ensure_ascii=False))
        print("프로젝트 최상위 .env에 두 모의투자 전용 키를 추가하고 다시 실행하세요.")
        return 1
    result = probe_oauth(appkey, secret)
    print(json.dumps(result, ensure_ascii=False))
    if result["ok"]:
        print("OAuth 연결만 확인됨. MNQ 모의시세/주문 권한은 별도 검증해야 합니다.")
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
