"""Read-only MNQ contract discovery via LS OPEN API o3101.

STRICT LIMITS:
  * Uses only LS_DEMO_APP_KEY / LS_DEMO_APP_SECRET from .env or environment.
  * Never sends an account inquiry, order, modify or cancel request.
  * Token and credentials are never written or printed.
  * An OAuth token or master listing does NOT establish simulation/order access.
"""
from __future__ import annotations

import json
import re
import sys

import httpx

from .ls_auth_probe import TOKEN_URL, read_demo_credentials

BASE_URL = "https://openapi.ls-sec.co.kr:8080"
MASTER_URL = BASE_URL + "/overseas-futureoption/market-data"
TR_CODE = "o3101"
MASTER_REQUEST = {"o3101InBlock": {"gubun": "1"}}

_ALLOWED_RESPONSE_CODES = {"0", "0000", "00000"}
_SYMBOL_KEYS = {"symbol", "shcode", "code", "symcode", "symbolcode", "isucode", "shortcode", "keysymbol"}


def _rows(response: dict) -> list[dict]:
    """Read only known OutBlock arrays; never traverse account/token fields."""
    for container in (response, response.get("data")):
        if not isinstance(container, dict):
            continue
        for key, val in container.items():
            if not key.lower().startswith("o3101outblock"):
                continue
            if isinstance(val, list):
                return [row for row in val if isinstance(row, dict)]
            if isinstance(val, dict):
                for child in val.values():
                    if isinstance(child, list):
                        return [row for row in child if isinstance(row, dict)]
    return []


def _contract_code(row: dict) -> str | None:
    for key, val in row.items():
        if key.lower().replace("_", "") not in _SYMBOL_KEYS:
            continue
        if isinstance(val, str) and 2 <= len(val.strip()) <= 40:
            return val.strip()
    return None


def probe_mnq_master(
    appkey: str, appsecret: str, client: httpx.Client | None = None,
) -> dict:
    """Send OAuth request followed by ONE o3101 request, no retries/orders."""
    if not appkey or not appsecret:
        return {"ok": False, "stage": "input", "reason": "MISSING_DEMO_CREDENTIALS"}
    owned = client is None
    client = client or httpx.Client(timeout=15, follow_redirects=False)
    try:
        token_response = client.post(
            TOKEN_URL,
            data={"grant_type": "client_credentials", "appkey": appkey,
                  "appsecretkey": appsecret, "scope": "oob"},
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        if token_response.status_code != 200:
            return {"ok": False, "stage": "oauth", "http_status": token_response.status_code}
        try:
            token_data = token_response.json()
        except ValueError:
            return {"ok": False, "stage": "oauth", "reason": "INVALID_JSON"}
        token = token_data.get("access_token") if isinstance(token_data, dict) else None
        if not isinstance(token, str) or not token:
            return {"ok": False, "stage": "oauth", "reason": "ACCESS_TOKEN_MISSING"}

        result = client.post(
            MASTER_URL,
            headers={
                "authorization": "Bearer " + token,
                "content-type": "application/json; charset=UTF-8",
                "tr_cd": TR_CODE,
                "tr_cont": "N",
                "tr_cont_key": "",
            },
            json=MASTER_REQUEST,
        )
        if result.status_code != 200:
            return {"ok": False, "stage": "master", "http_status": result.status_code,
                    "reason": "MASTER_HTTP_ERROR"}
        try:
            response = result.json()
        except ValueError:
            return {"ok": False, "stage": "master", "reason": "INVALID_JSON"}
        if not isinstance(response, dict):
            return {"ok": False, "stage": "master", "reason": "INVALID_RESPONSE_SHAPE"}
        broker_code = response.get("rsp_cd")
        if broker_code is not None and str(broker_code).strip() not in _ALLOWED_RESPONSE_CODES:
            safe_code = re.sub(r"[^0-9A-Za-z_-]", "", str(broker_code))[:24]
            return {"ok": False, "stage": "master", "reason": "BROKER_REJECTED_TR",
                    "broker_response_code": safe_code}

        rows = _rows(response)
        matching = []
        for row in rows:
            code = _contract_code(row)
            if code and "MNQ" in code.upper() and code not in matching:
                matching.append(code)
        return {
            "ok": True,
            "stage": "master",
            "master_records": len(rows),
            "mnq_symbols": matching[:20],
            "mnq_listed_in_master": bool(matching),
            "simulation_account_verified": False,
            "mnq_quote_verified": False,
            "order_permission_verified": False,
            "notice": "READ_ONLY_MASTER_QUERY_ONLY",
        }
    except httpx.RequestError:
        return {"ok": False, "stage": "network", "reason": "NETWORK_FAILURE"}
    finally:
        if owned:
            client.close()


def main() -> int:
    key, secret = read_demo_credentials()
    print("LS 해외선물 MNQ 마스터 조회 — OAuth + o3101 1회 (주문/계좌 조회 없음)")
    result = probe_mnq_master(key, secret)
    print(json.dumps(result, ensure_ascii=False))
    if not result["ok"]:
        print("실패했어도 주문을 시도하지 않습니다. 오류 상태만 알려주세요.")
    elif not result["mnq_listed_in_master"]:
        print("MNQ가 조회되지 않았습니다. 이 결과만으로 모의투자 주문 가능 여부를 판단할 수 없습니다.")
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
