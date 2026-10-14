"""LS OPEN API o3105 read-only MNQ current-quote diagnostic.

This performs ONE OAuth and ONE overseas-futures price/info request.
It NEVER reads account data and NEVER transmits orders. A successful
snapshot is not proof of real-time market-data entitlement.
"""
from __future__ import annotations

import json
from math import isfinite
import re
import sys

import httpx

from .ls_auth_probe import TOKEN_URL, read_demo_credentials
from .ls_mnq_probe import MASTER_URL

VALID_MNQ = re.compile(r"^MNQ[FGHJKMNQUVXZ][0-9]{2}$")
TR = "o3105"


def _as_positive_price(value: object) -> float | None:
    try:
        price = float(value)
    except (ValueError, TypeError):
        return None
    return price if isfinite(price) and price > 0 else None


def probe_mnq_quote(
    appkey: str, secret: str, symbol: str = "MNQZ26",
    client: httpx.Client | None = None,
) -> dict:
    """Fail closed; never print bearer token or unrestricted API response."""
    if not VALID_MNQ.fullmatch(symbol):
        return {"ok": False, "stage": "input", "reason": "INVALID_MNQ_CONTRACT"}
    if not appkey or not secret:
        return {"ok": False, "stage": "input", "reason": "MISSING_DEMO_CREDENTIALS"}

    owned = client is None
    client = client or httpx.Client(timeout=15, follow_redirects=False)
    try:
        auth = client.post(
            TOKEN_URL,
            data={"grant_type": "client_credentials", "appkey": appkey,
                  "appsecretkey": secret, "scope": "oob"},
            headers={"content-type": "application/x-www-form-urlencoded"},
        )
        if auth.status_code != 200:
            return {"ok": False, "stage": "oauth", "http_status": auth.status_code}
        try:
            auth_data = auth.json()
        except ValueError:
            return {"ok": False, "stage": "oauth", "reason": "INVALID_AUTH_JSON"}
        token = auth_data.get("access_token") if isinstance(auth_data, dict) else None
        if not isinstance(token, str) or not token:
            return {"ok": False, "stage": "oauth", "reason": "NO_ACCESS_TOKEN"}
        quote = client.post(
            MASTER_URL,
            headers={
                "authorization": "Bearer " + token,
                "content-type": "application/json; charset=UTF-8",
                "tr_cd": TR,
                "tr_cont": "N",
                "tr_cont_key": "",
            },
            json={"o3105InBlock": {"symbol": symbol}},
        )
        if quote.status_code != 200:
            return {"ok": False, "stage": "quote", "http_status": quote.status_code,
                    "reason": "QUOTE_HTTP_ERROR"}
        try:
            data = quote.json()
        except ValueError:
            return {"ok": False, "stage": "quote", "reason": "INVALID_QUOTE_JSON"}
        if not isinstance(data, dict):
            return {"ok": False, "stage": "quote", "reason": "INVALID_QUOTE_SHAPE"}
        status = data.get("rsp_cd")
        if status is not None and str(status).strip() not in ("0", "0000", "00000"):
            return {"ok": False, "stage": "quote", "reason": "BROKER_REJECTED_TR",
                    "broker_response_code": re.sub(r"[^0-9A-Za-z_-]", "", str(status))[:24]}
        block = data.get("o3105OutBlock")
        if not isinstance(block, dict):
            return {"ok": False, "stage": "quote", "reason": "MISSING_O3105_OUTBLOCK"}
        response_symbol = str(block.get("Symbol") or "").strip().upper()
        if response_symbol != symbol:
            return {"ok": False, "stage": "quote", "reason": "CONTRACT_MISMATCH"}
        last_trade = _as_positive_price(block.get("TrdP"))
        return {
            "ok": True,
            "stage": "quote",
            "contract": response_symbol,
            "last_trade_price": last_trade,
            "trade_date_local": str(block.get("OvsDate") or "")[:8],
            "trade_time_local": str(block.get("TrdTm") or "")[:6],
            "trade_date_korea": str(block.get("KorDate") or "")[:8],
            "trade_time_korea": str(block.get("RcvTm") or "")[:6],
            "exchange": str(block.get("ExchCd") or "")[:10],
            "quote_snapshot_received": last_trade is not None,
            "real_time_verified": False,
            "simulation_account_verified": False,
            "order_permission_verified": False,
            "notice": "READ_ONLY_SNAPSHOT_NOT_REALTIME_PROOF",
        }
    except httpx.RequestError:
        return {"ok": False, "stage": "network", "reason": "NETWORK_ERROR"}
    finally:
        if owned:
            client.close()


def main() -> int:
    print("LS MNQZ26 o3105 현재가 조회 (1회, 계좌조회/주문 없음)")
    key, secret = read_demo_credentials()
    result = probe_mnq_quote(key, secret)
    print(json.dumps(result, ensure_ascii=False))
    if result.get("ok"):
        print("현재가 스냅샷 결과입니다. 실시간성 및 주문 권한은 아직 확인되지 않았습니다.")
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
