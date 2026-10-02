"""Current-only Nasdaq-100 universe ingestion with survivorship safeguards."""

from __future__ import annotations

from datetime import date
from io import StringIO
import re
from typing import Any, Mapping

import pandas as pd

from src.nq.providers.base import HttpClient, ProviderError, response_json, utc_now


UNIVERSE_COLUMNS = [
    "ticker", "company_name", "sector", "industry", "index_weight",
    "weight_type", "as_of_date", "source", "source_role", "retrieved_at",
    "historical_membership_status", "historical_research_allowed",
    "current_dashboard_allowed", "quality_status", "notes",
]
PROXY_EXCLUSION_COLUMNS = ["raw_symbol", "description", "reason", "weight", "retrieved_at"]
MIN_SECURITY_COUNT = 95
MAX_SECURITY_COUNT = 110
TICKER_PATTERN = re.compile(r"^[A-Z0-9][A-Z0-9.\-]{0,9}$")


def empty_universe() -> pd.DataFrame:
    return pd.DataFrame(columns=UNIVERSE_COLUMNS)


def empty_proxy_exclusions() -> pd.DataFrame:
    return pd.DataFrame(columns=PROXY_EXCLUSION_COLUMNS)


def _first(row: Mapping[str, Any], *names: str) -> Any:
    for name in names:
        if row.get(name) not in (None, ""):
            return row[name]
    return None


def _flat_column_name(column: Any) -> str:
    if isinstance(column, tuple):
        parts = [str(value).strip() for value in column if str(value).strip() and not str(value).startswith("Unnamed")]
        return " ".join(parts)
    return str(column).strip()


def _semantic_column(columns: Mapping[str, str], *required_terms: str) -> str | None:
    for normalized, original in columns.items():
        if all(term in normalized for term in required_terms):
            return original
    return None


def validate_current_universe(frame: pd.DataFrame) -> pd.DataFrame:
    """Fail closed when an alleged official current universe is not credible."""

    if frame.empty:
        raise ProviderError("Nasdaq universe contained no usable securities")
    if not MIN_SECURITY_COUNT <= len(frame) <= MAX_SECURITY_COUNT:
        raise ProviderError(
            f"Nasdaq universe security count outside expected range "
            f"({MIN_SECURITY_COUNT}-{MAX_SECURITY_COUNT})"
        )
    if frame["ticker"].duplicated().any():
        raise ProviderError("Nasdaq universe contains duplicate security symbols")
    if not frame["ticker"].map(lambda value: bool(TICKER_PATTERN.fullmatch(str(value)))).all():
        raise ProviderError("Nasdaq universe contains malformed security symbols")
    company_coverage = frame["company_name"].astype(str).str.strip().ne("").mean()
    if company_coverage < 0.95:
        raise ProviderError("Nasdaq universe is missing too many company names")
    roles = set(frame["source_role"].astype(str))
    official = roles.issubset({"OFFICIAL_CURRENT", "OFFICIAL_CURRENT_HTML"})
    proxy = roles == {"PROXY_QQQ_HOLDINGS"}
    if official and not frame["source"].astype(str).str.startswith("Nasdaq").all():
        raise ProviderError("Nasdaq universe source is not official")
    if proxy and not frame["source"].eq("Alpha Vantage QQQ ETF_PROFILE").all():
        raise ProviderError("QQQ proxy universe source label is invalid")
    if not official and not proxy:
        raise ProviderError("Current universe source role is unsupported")
    if frame["historical_research_allowed"].astype(bool).any():
        raise ProviderError("Current Nasdaq membership cannot be enabled for historical research")
    return frame.sort_values("ticker").reset_index(drop=True)


def parse_nasdaq_universe(
    payload: Mapping[str, Any],
    *,
    as_of: date,
    retrieved_at: str | None = None,
) -> pd.DataFrame:
    data = payload.get("data")
    if not isinstance(data, Mapping):
        raise ProviderError("Nasdaq universe response missing data object")
    raw_rows = data.get("rows")
    if raw_rows is None and isinstance(data.get("table"), Mapping):
        raw_rows = data["table"].get("rows")
    if not isinstance(raw_rows, list) or not raw_rows:
        raise ProviderError("Nasdaq universe response missing constituent rows")
    timestamp = retrieved_at or utc_now()
    rows: list[dict[str, Any]] = []
    for raw in raw_rows:
        if not isinstance(raw, Mapping):
            continue
        ticker = str(_first(raw, "symbol", "ticker") or "").strip().upper()
        if not ticker:
            continue
        raw_weight = _first(raw, "weight", "indexWeight", "index_weight")
        weight = pd.to_numeric(str(raw_weight).replace("%", ""), errors="coerce")
        if pd.notna(weight) and isinstance(raw_weight, str) and "%" in raw_weight:
            weight = float(weight) / 100.0
        rows.append(
            {
                "ticker": ticker,
                "company_name": _first(raw, "companyName", "company_name", "name") or "",
                "sector": _first(raw, "sector") or "",
                "industry": _first(raw, "industry") or "",
                "index_weight": float(weight) if pd.notna(weight) else pd.NA,
                "weight_type": "OFFICIAL_NDX_WEIGHT" if pd.notna(weight) else "UNAVAILABLE",
                "as_of_date": as_of.isoformat(),
                "source": "Nasdaq official public endpoint",
                "source_role": "OFFICIAL_CURRENT",
                "retrieved_at": timestamp,
                "historical_membership_status": "DEFERRED_SURVIVORSHIP_RISK",
                "historical_research_allowed": False,
                "current_dashboard_allowed": True,
                "quality_status": "OK",
                "notes": "Current membership only; must not be applied retrospectively.",
            }
        )
    return validate_current_universe(pd.DataFrame(rows, columns=UNIVERSE_COLUMNS))


def parse_nasdaq_html_universe(
    html: str,
    *,
    as_of: date,
    retrieved_at: str | None = None,
) -> pd.DataFrame:
    """Parse the semantically identified official NDX weighting table."""

    try:
        tables = pd.read_html(StringIO(html))
    except (ImportError, ValueError) as exc:
        raise ProviderError("Official Nasdaq HTML contained no readable tables") from exc

    selected: tuple[pd.DataFrame, str, str, str | None] | None = None
    for table in tables:
        candidate = table.copy()
        candidate.columns = [_flat_column_name(column) for column in candidate.columns]
        normalized = {
            re.sub(r"[^a-z0-9%]+", " ", column.lower()).strip(): column
            for column in candidate.columns
        }
        symbol_column = _semantic_column(normalized, "security", "symbol")
        company_column = _semantic_column(normalized, "company", "name")
        if symbol_column and company_column:
            weight_column = next(
                (original for label, original in normalized.items() if "weight" in label),
                None,
            )
            selected = candidate, company_column, symbol_column, weight_column
            break
    if selected is None:
        raise ProviderError("Official Nasdaq HTML missing Company Name/Security Symbol table")

    table, company_column, symbol_column, weight_column = selected
    timestamp = retrieved_at or utc_now()
    symbols = table[symbol_column].fillna("").astype(str).str.strip().str.upper()
    companies = table[company_column].fillna("").astype(str).str.strip()

    weights = pd.Series(pd.NA, index=table.index, dtype="Float64")
    weight_type = "OFFICIAL_WEIGHT_UNAVAILABLE"
    if weight_column is not None:
        raw_weights = table[weight_column].fillna("").astype(str).str.strip()
        header_declares_percent = "%" in weight_column or "percent" in weight_column.lower()
        values_declare_percent = raw_weights.ne("").all() and raw_weights.str.endswith("%").all()
        if header_declares_percent or values_declare_percent:
            parsed = pd.to_numeric(raw_weights.str.rstrip("%"), errors="coerce") / 100.0
            if (
                parsed.notna().all()
                and parsed.between(0, 1).all()
                and 0.98 <= float(parsed.sum()) <= 1.02
            ):
                weights = parsed.astype("Float64")
                weight_type = "OFFICIAL_NDX_WEIGHT"

    rows = pd.DataFrame(
        {
            "ticker": symbols,
            "company_name": companies,
            "sector": "",
            "industry": "",
            "index_weight": weights,
            "weight_type": weight_type,
            "as_of_date": as_of.isoformat(),
            "source": "Nasdaq Indexes NDX Weighting",
            "source_role": "OFFICIAL_CURRENT_HTML",
            "retrieved_at": timestamp,
            "historical_membership_status": "DEFERRED_SURVIVORSHIP_RISK",
            "historical_research_allowed": False,
            "current_dashboard_allowed": True,
            "quality_status": "OK",
            "notes": "Official current HTML snapshot; must not be applied retrospectively.",
        },
        columns=UNIVERSE_COLUMNS,
    )
    rows = rows.loc[rows["ticker"].ne("")].reset_index(drop=True)
    return validate_current_universe(rows)


def parse_qqq_etf_profile(
    payload: Mapping[str, Any],
    *,
    as_of: date,
    retrieved_at: str | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame, int]:
    """Normalize current QQQ holdings as an explicitly labeled proxy universe."""

    raw_holdings = payload.get("holdings")
    if not isinstance(raw_holdings, list) or not raw_holdings:
        raise ProviderError("Alpha Vantage ETF_PROFILE missing QQQ holdings")
    timestamp = retrieved_at or utc_now()
    included: list[dict[str, Any]] = []
    excluded: list[dict[str, Any]] = []
    for raw in raw_holdings:
        if not isinstance(raw, Mapping):
            excluded.append({"raw_symbol": "", "description": "", "reason": "INVALID_HOLDING_ROW", "weight": None, "retrieved_at": timestamp})
            continue
        raw_symbol = str(_first(raw, "symbol", "ticker") or "").strip()
        symbol = raw_symbol.upper()
        description = str(_first(raw, "description", "name", "companyName") or "").strip()
        raw_weight = _first(raw, "weight", "portfolio_weight")
        security_type = str(_first(raw, "assetType", "asset_type", "type") or "").strip().upper()
        searchable = f"{symbol} {description} {security_type}".upper()
        reason = ""
        if not symbol:
            reason = "EMPTY_SYMBOL"
        elif any(term in searchable for term in ("CASH EQUIVALENT", "MONEY MARKET", "CURRENCY HOLDING")):
            reason = "NON_EQUITY_PLACEHOLDER"
        elif symbol in {"CASH", "USD", "US DOLLAR", "N/A", "NA"}:
            reason = "NON_EQUITY_PLACEHOLDER"
        elif security_type in {"CASH", "CURRENCY", "MONEY MARKET", "CASH EQUIVALENT"}:
            reason = "NON_EQUITY_ASSET_TYPE"
        elif not TICKER_PATTERN.fullmatch(symbol):
            reason = "MALFORMED_SYMBOL"
        if reason:
            excluded.append({"raw_symbol": raw_symbol, "description": description, "reason": reason, "weight": raw_weight, "retrieved_at": timestamp})
            continue
        weight = pd.to_numeric(str(raw_weight).rstrip("%"), errors="coerce")
        if pd.notna(weight) and isinstance(raw_weight, str) and raw_weight.strip().endswith("%"):
            weight = float(weight) / 100.0
        included.append({"ticker": symbol, "company_name": description, "_weight": weight})

    normalized = pd.DataFrame(included)
    if normalized.empty:
        raise ProviderError("Alpha Vantage QQQ profile contained no usable securities")
    numeric_weights = pd.to_numeric(normalized["_weight"], errors="coerce")
    if numeric_weights.notna().all() and float(numeric_weights.sum()) > 1.5:
        numeric_weights = numeric_weights / 100.0
    valid_weights = numeric_weights.between(0, 1) | numeric_weights.isna()
    if not valid_weights.all():
        numeric_weights = pd.Series(pd.NA, index=normalized.index, dtype="Float64")
    rows = pd.DataFrame(
        {
            "ticker": normalized["ticker"],
            "company_name": normalized["company_name"],
            "sector": "",
            "industry": "",
            "index_weight": numeric_weights.astype("Float64"),
            "weight_type": "PROXY_QQQ_WEIGHT",
            "as_of_date": as_of.isoformat(),
            "source": "Alpha Vantage QQQ ETF_PROFILE",
            "source_role": "PROXY_QQQ_HOLDINGS",
            "retrieved_at": timestamp,
            "historical_membership_status": "DEFERRED_SURVIVORSHIP_RISK",
            "historical_research_allowed": False,
            "current_dashboard_allowed": True,
            "quality_status": "PROXY_CURRENT",
            "notes": "Current QQQ holdings proxy; not official NDX membership and never retrospective.",
        },
        columns=UNIVERSE_COLUMNS,
    )
    exclusions = pd.DataFrame(excluded, columns=PROXY_EXCLUSION_COLUMNS)
    return validate_current_universe(rows), exclusions, len(raw_holdings)


class NasdaqUniverseProvider:
    def __init__(
        self,
        url: str,
        *,
        fallback_url: str,
        proxy_url: str | None = None,
        alpha_vantage_api_key: str | None = None,
        client: HttpClient | None = None,
    ) -> None:
        self.url = url
        self.fallback_url = fallback_url
        self.proxy_url = proxy_url
        self.alpha_vantage_api_key = (alpha_vantage_api_key or "").strip()
        self.client = client or HttpClient()
        self.proxy_exclusions = empty_proxy_exclusions()
        self.raw_proxy_holding_count = 0

    def fetch_json(self, as_of: date) -> pd.DataFrame:
        response = self.client.request(
            "GET",
            self.url,
            headers={
                "User-Agent": "Mozilla/5.0 NQResearch/1.0",
                "Accept": "application/json, text/plain, */*",
                "Origin": "https://www.nasdaq.com",
                "Referer": "https://www.nasdaq.com/",
            },
        )
        payload = response_json(response)
        if not isinstance(payload, Mapping):
            raise ProviderError("Nasdaq universe returned non-object JSON")
        return parse_nasdaq_universe(payload, as_of=as_of)

    def fetch_official_html(self, as_of: date) -> pd.DataFrame:
        response = self.client.request(
            "GET",
            self.fallback_url,
            headers={
                "User-Agent": "Mozilla/5.0 NQResearch/1.0",
                "Accept": "text/html,application/xhtml+xml",
            },
        )
        return parse_nasdaq_html_universe(response.text, as_of=as_of)

    def fetch_qqq_proxy(self, as_of: date) -> pd.DataFrame:
        if not self.proxy_url or not self.alpha_vantage_api_key:
            raise ProviderError("Alpha Vantage QQQ proxy credentials are unavailable")
        response = self.client.request(
            "GET",
            self.proxy_url,
            params={"function": "ETF_PROFILE", "symbol": "QQQ", "apikey": self.alpha_vantage_api_key},
        )
        payload = response_json(response)
        if not isinstance(payload, Mapping):
            raise ProviderError("Alpha Vantage ETF_PROFILE returned non-object JSON")
        frame, exclusions, raw_count = parse_qqq_etf_profile(payload, as_of=as_of)
        self.proxy_exclusions = exclusions
        self.raw_proxy_holding_count = raw_count
        return frame

    def fetch(self, as_of: date) -> pd.DataFrame:
        try:
            return self.fetch_json(as_of)
        except ProviderError as primary_error:
            try:
                return self.fetch_official_html(as_of)
            except ProviderError as fallback_error:
                try:
                    return self.fetch_qqq_proxy(as_of)
                except ProviderError as proxy_error:
                    status = proxy_error.status_code or fallback_error.status_code or primary_error.status_code
                    raise ProviderError(
                        "Nasdaq JSON, official HTML, and QQQ proxy universe sources all failed",
                        status_code=status,
                    ) from proxy_error
