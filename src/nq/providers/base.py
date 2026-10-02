"""Shared provider primitives with bounded retries and secret-safe errors."""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import random
import time
from typing import Any, Callable, Iterable, Mapping
from uuid import uuid4

import pandas as pd
import requests

from src.operations.market_inputs import load_env_file


ROOT = Path(__file__).resolve().parents[3]
HEALTH_STATUSES = {
    "OK",
    "KEY_MISSING",
    "AUTH_FAILED",
    "RATE_LIMITED",
    "ENTITLEMENT_LIMITED",
    "SCHEMA_CHANGED",
    "REQUEST_FAILED",
    "NETWORK_FAILED",
    "DEFERRED",
}
SECRET_NAMES = (
    "FRED_API_KEY",
    "EIA_API_KEY",
    "ALPHAVANTAGE_API_KEY",
    "FINNHUB_API_KEY",
    "BEA_API_KEY",
    "BLS_API_KEY",
    "CENSUS_API_KEY",
    "EODHD_API_KEY",
    "SEC_USER_AGENT",
)


class ProviderError(RuntimeError):
    """A provider request failed without embedding a credential-bearing URL."""

    def __init__(self, message: str, *, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


def load_provider_environment(path: Path | None = None) -> None:
    load_env_file(path if path is not None else ROOT / ".env")


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def credential_detected(name: str) -> bool:
    return bool(os.getenv(name, "").strip())


def redact_secrets(value: str, names: Iterable[str] = SECRET_NAMES) -> str:
    result = str(value)
    for name in names:
        secret = os.getenv(name, "").strip()
        if secret:
            result = result.replace(secret, "[REDACTED]")
    return result


class HttpClient:
    """Small requests wrapper with bounded 429/5xx retries and jitter."""

    def __init__(
        self,
        *,
        session: requests.Session | None = None,
        attempts: int = 4,
        timeout: float = 30.0,
        sleeper: Callable[[float], None] = time.sleep,
        jitter: Callable[[], float] = random.random,
    ) -> None:
        self.session = session or requests.Session()
        self.attempts = max(1, int(attempts))
        self.timeout = float(timeout)
        self.sleeper = sleeper
        self.jitter = jitter

    def request(
        self,
        method: str,
        url: str,
        *,
        expected: Iterable[int] = (200,),
        **kwargs: Any,
    ) -> requests.Response:
        expected_codes = set(expected)
        last_status: int | None = None
        last_error = "unknown"
        for attempt in range(self.attempts):
            try:
                response = self.session.request(
                    method,
                    url,
                    timeout=kwargs.pop("timeout", self.timeout),
                    **kwargs,
                )
                last_status = response.status_code
                if response.status_code in expected_codes:
                    return response
                if response.status_code not in {429, 500, 502, 503, 504}:
                    raise ProviderError(
                        f"permanent provider HTTP failure ({response.status_code})",
                        status_code=response.status_code,
                    )
                last_error = f"retryable HTTP {response.status_code}"
            except ProviderError:
                raise
            except requests.RequestException as exc:
                last_error = type(exc).__name__
            if attempt + 1 < self.attempts:
                retry_after = 0.0
                if last_status == 429 and "response" in locals():
                    try:
                        retry_after = float(response.headers.get("Retry-After", "0"))
                    except ValueError:
                        retry_after = 0.0
                delay = max(retry_after, min(2**attempt, 8) + self.jitter())
                self.sleeper(delay)
        raise ProviderError(
            f"provider request failed after {self.attempts} attempts: {last_error}",
            status_code=last_status,
        )


def response_json(response: requests.Response) -> Mapping[str, Any] | list[Any]:
    try:
        payload = response.json()
    except (ValueError, json.JSONDecodeError) as exc:
        raise ProviderError("provider returned invalid JSON") from exc
    if not isinstance(payload, (dict, list)):
        raise ProviderError("provider returned unsupported JSON schema")
    return payload


def atomic_json(value: Any, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + f".{uuid4().hex}.tmp")
    temporary.write_text(
        json.dumps(value, indent=2, sort_keys=True, default=str, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)


def atomic_csv(frame: pd.DataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + f".{uuid4().hex}.tmp")
    frame.to_csv(temporary, index=False, encoding="utf-8", lineterminator="\n")
    temporary.replace(path)


class MarketDataProvider(ABC):
    """Interface shared by Finnhub, Yahoo, and a future CQG provider."""

    @abstractmethod
    def connect(self) -> None: ...

    @abstractmethod
    def disconnect(self) -> None: ...

    @abstractmethod
    def subscribe(self, symbols: Iterable[str]) -> None: ...

    @abstractmethod
    def unsubscribe(self, symbols: Iterable[str]) -> None: ...

    @abstractmethod
    def get_quote(self, symbol: str) -> Mapping[str, Any] | None: ...

    @abstractmethod
    def health(self) -> Mapping[str, Any]: ...
