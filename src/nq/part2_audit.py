"""NQ Part 2 Pass 1 provider, PIT, event, and live-data audit orchestration."""

from __future__ import annotations

from datetime import date, datetime, timezone
from hashlib import sha256
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import subprocess
from typing import Any, Mapping

import pandas as pd
import yaml

from src.nq.events import EVENT_COLUMNS, EVENT_METRIC_COLUMNS, normalize_earnings_events, normalize_event_metric
from src.nq.fundamentals import CURRENT_SNAPSHOT_COLUMNS, augment_snapshot_with_alpha, build_current_fundamental_snapshot, feature_audit
from src.nq.providers.alpha_vantage import (
    AlphaVantageQueue,
    CURRENT_ESTIMATE_COLUMNS,
    REPORTED_EARNINGS_COLUMNS,
    classify_alpha_payload,
    collect_alpha_symbol_queue,
    normalize_earnings_calendar_csv,
)
from src.nq.providers.base import (
    HEALTH_STATUSES,
    HttpClient,
    ProviderError,
    atomic_csv,
    atomic_json,
    credential_detected,
    load_provider_environment,
    response_json,
    utc_now,
)
from src.nq.providers.ndx_universe import (
    PROXY_EXCLUSION_COLUMNS,
    UNIVERSE_COLUMNS,
    NasdaqUniverseProvider,
    empty_proxy_exclusions,
    empty_universe,
)
from src.nq.providers.sec_edgar import (
    FUNDAMENTAL_COLUMNS,
    SecEdgarProvider,
    derive_free_cash_flow,
    normalize_ticker,
    normalize_companyfacts,
    parse_sec_ticker_mapping,
)
from src.nq.providers.yahoo_live import YahooAuxiliaryProvider


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = ROOT / "config/nq_part2_v1.yaml"
EVENT_CONFIG = ROOT / "config/nq_events_v1.yaml"
LIVE_CONFIG = ROOT / "config/nq_live_sources_v1.yaml"
PROVIDER_ORDER = ("SEC", "Alpha Vantage", "Finnhub", "FRED", "EIA", "BEA", "BLS", "Census", "EODHD")
HEALTH_COLUMNS = [
    "provider", "credential_required", "credential_detected", "connectivity_status",
    "http_status_if_applicable", "entitlement_status", "rate_limit_status",
    "sample_endpoint", "tested_at", "notes",
]
SOURCE_AUDIT_COLUMNS = [
    "dataset", "provider", "source_tier", "source_role", "availability_status",
    "point_in_time_status", "historical_research_allowed", "current_dashboard_allowed",
    "as_of_date", "retrieved_at", "notes",
]


def load_part2_config(path: Path = DEFAULT_CONFIG) -> dict[str, Any]:
    config = yaml.safe_load(path.read_text(encoding="utf-8"))
    if config.get("schema_version") != 1 or config.get("part") != 2 or config.get("pass") != 1:
        raise ValueError("NQ Part 2 config must declare schema_version=1, part=2, pass=1")
    if str(config["research_end"]) != "2025-12-31" or str(config["oos_start"]) != "2026-01-01":
        raise ValueError("Part 2 must preserve the 2025 research end and 2026 OOS boundary")
    if config["governance"]["pass2_statistics_allowed"]:
        raise ValueError("Part 2 Pass 1 cannot enable statistical relationship research")
    return config


def file_sha256(path: Path) -> str:
    digest = sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _path_key(path: Path) -> str:
    return str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else path.name


def _git(*args: str) -> str:
    try:
        return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()
    except Exception:
        return "unknown"


def _health_row(
    provider: str,
    *,
    credential_required: bool,
    detected: bool,
    status: str,
    endpoint: str,
    tested_at: str,
    http_status: int | None = None,
    entitlement: str = "NOT_TESTED",
    rate_limit: str = "NOT_OBSERVED",
    notes: str = "",
) -> dict[str, Any]:
    if status not in HEALTH_STATUSES:
        raise ValueError(f"unsupported health status: {status}")
    return {
        "provider": provider,
        "credential_required": credential_required,
        "credential_detected": detected,
        "connectivity_status": status,
        "http_status_if_applicable": http_status,
        "entitlement_status": entitlement,
        "rate_limit_status": rate_limit,
        "sample_endpoint": endpoint,
        "tested_at": tested_at,
        "notes": notes,
    }


def _status_from_error(exc: ProviderError) -> str:
    if exc.status_code == 429:
        return "RATE_LIMITED"
    if exc.status_code in {401, 403}:
        return "AUTH_FAILED"
    return "NETWORK_FAILED"


def classify_bls_payload(payload: Any) -> str:
    """Classify the documented BLS Public Data API v2 response envelope."""

    if not isinstance(payload, Mapping):
        return "SCHEMA_CHANGED"
    status = str(payload.get("status", ""))
    messages = payload.get("message", [])
    message_text = " ".join(str(value) for value in messages) if isinstance(messages, list) else str(messages)
    if status != "REQUEST_SUCCEEDED":
        lowered = message_text.lower()
        if any(term in lowered for term in ("registration key", "invalid key", "unauthorized")):
            return "AUTH_FAILED"
        if any(term in lowered for term in ("request limit", "daily threshold", "rate limit", "too many")):
            return "RATE_LIMITED"
        return "REQUEST_FAILED"
    results = payload.get("Results")
    series = results.get("series") if isinstance(results, Mapping) else None
    if not isinstance(series, list) or not series:
        return "SCHEMA_CHANGED"
    for item in series:
        if not isinstance(item, Mapping) or not str(item.get("seriesID", "")).strip():
            return "SCHEMA_CHANGED"
        observations = item.get("data")
        if not isinstance(observations, list) or not observations:
            return "SCHEMA_CHANGED"
        if not all(
            isinstance(observation, Mapping)
            and all(field in observation for field in ("year", "period", "value"))
            for observation in observations
        ):
            return "SCHEMA_CHANGED"
    return "OK"


def classify_census_payload(payload: Any) -> str:
    """Validate the small ACS response used only for connectivity health."""

    if isinstance(payload, Mapping) and any(key in payload for key in ("error", "errors")):
        message = str(payload.get("error", payload.get("errors", ""))).lower()
        if "key" in message and any(term in message for term in ("invalid", "missing", "unauthorized")):
            return "AUTH_FAILED"
        return "REQUEST_FAILED"
    if not isinstance(payload, list) or len(payload) < 2 or not isinstance(payload[0], list):
        return "SCHEMA_CHANGED"
    header = [str(value) for value in payload[0]]
    required = {"NAME", "B01001_001E", "us"}
    if not required.issubset(header):
        return "SCHEMA_CHANGED"
    if not all(isinstance(row, list) and len(row) == len(header) for row in payload[1:]):
        return "SCHEMA_CHANGED"
    return "OK"


def classify_census_http_error(status_code: int, response_text: str) -> str:
    if status_code in {401, 403}:
        return "AUTH_FAILED"
    lowered = response_text.lower()
    if status_code == 400 and "key" in lowered and any(term in lowered for term in ("invalid", "missing", "unauthorized")):
        return "AUTH_FAILED"
    return "SCHEMA_CHANGED"


def run_provider_health(
    *,
    client: HttpClient | None = None,
    tested_at: str | None = None,
    environ: Mapping[str, str] | None = None,
) -> pd.DataFrame:
    """Run one small request per available credential; optional failures do not abort."""

    environment = os.environ if environ is None else environ
    http = client or HttpClient(attempts=2, timeout=20)
    timestamp = tested_at or utc_now()
    specs = {
        "SEC": ("SEC_USER_AGENT", "https://www.sec.gov/files/company_tickers.json", True),
        "Alpha Vantage": ("ALPHAVANTAGE_API_KEY", "https://www.alphavantage.co/query", True),
        "Finnhub": ("FINNHUB_API_KEY", "https://finnhub.io/api/v1/quote", True),
        "FRED": ("FRED_API_KEY", "https://api.stlouisfed.org/fred/series", True),
        "EIA": ("EIA_API_KEY", "https://api.eia.gov/v2/", True),
        "BEA": ("BEA_API_KEY", "https://apps.bea.gov/api/data", True),
        "BLS": ("BLS_API_KEY", "https://api.bls.gov/publicAPI/v2/timeseries/data/", True),
        "Census": ("CENSUS_API_KEY", "https://api.census.gov/data/2023/acs/acs1", True),
        "EODHD": ("EODHD_API_KEY", "https://eodhd.com/api/real-time/AAPL.US", True),
    }
    rows: list[dict[str, Any]] = []
    for provider in PROVIDER_ORDER:
        variable, endpoint, required = specs[provider]
        value = environment.get(variable, "").strip()
        detected = bool(value)
        if not detected:
            rows.append(_health_row(provider, credential_required=required, detected=False, status="KEY_MISSING", endpoint=endpoint, tested_at=timestamp, notes=f"{variable} not available in this runtime; no request attempted."))
            continue
        try:
            if provider == "SEC":
                response = http.request("GET", endpoint, headers={"User-Agent": value})
                payload = response_json(response)
                valid = isinstance(payload, Mapping) and bool(payload)
            elif provider == "Alpha Vantage":
                response = http.request("GET", endpoint, params={"function": "GLOBAL_QUOTE", "symbol": "IBM", "apikey": value})
                payload = response_json(response)
                alpha_status = classify_alpha_payload(payload)
                if alpha_status != "OK":
                    rows.append(_health_row(provider, credential_required=True, detected=True, status=alpha_status, endpoint=endpoint, tested_at=timestamp, http_status=response.status_code, rate_limit="OBSERVED" if alpha_status == "RATE_LIMITED" else "NOT_OBSERVED", notes="Provider returned an application-level status."))
                    continue
                valid = isinstance(payload, Mapping) and "Global Quote" in payload
            elif provider == "Finnhub":
                response = http.request("GET", endpoint, params={"symbol": "AAPL", "token": value})
                payload = response_json(response)
                valid = isinstance(payload, Mapping) and "c" in payload
            elif provider == "FRED":
                response = http.request("GET", endpoint, params={"series_id": "GDP", "api_key": value, "file_type": "json"})
                payload = response_json(response)
                valid = isinstance(payload, Mapping) and isinstance(payload.get("seriess"), list)
            elif provider == "EIA":
                response = http.request("GET", endpoint, params={"api_key": value})
                payload = response_json(response)
                valid = isinstance(payload, Mapping) and isinstance(payload.get("response"), Mapping)
            elif provider == "BEA":
                response = http.request("GET", endpoint, params={"UserID": value, "method": "GETDATASETLIST", "ResultFormat": "JSON"})
                payload = response_json(response)
                valid = isinstance(payload, Mapping) and "BEAAPI" in payload
            elif provider == "BLS":
                response = http.request("POST", endpoint, json={"seriesid": ["CUUR0000SA0"], "startyear": "2025", "endyear": "2025", "registrationkey": value})
                try:
                    payload = response_json(response)
                except ProviderError:
                    rows.append(_health_row(provider, credential_required=True, detected=True, status="SCHEMA_CHANGED", endpoint=endpoint, tested_at=timestamp, http_status=response.status_code, notes="BLS v2 returned a non-JSON or unsupported response envelope."))
                    continue
                bls_status = classify_bls_payload(payload)
                if bls_status != "OK":
                    rows.append(_health_row(provider, credential_required=True, detected=True, status=bls_status, endpoint=endpoint, tested_at=timestamp, http_status=response.status_code, notes="BLS v2 response did not contain a valid successful series envelope."))
                    continue
                valid = True
            elif provider == "Census":
                response = http.request(
                    "GET",
                    endpoint,
                    params={"get": "NAME,B01001_001E", "for": "us:*", "key": value},
                    expected=(200, 400, 401, 403),
                )
                if response.status_code != 200:
                    census_status = classify_census_http_error(response.status_code, response.text)
                    rows.append(_health_row(provider, credential_required=True, detected=True, status=census_status, endpoint=endpoint, tested_at=timestamp, http_status=response.status_code, notes="Census health query returned a classified HTTP error."))
                    continue
                try:
                    payload = response_json(response)
                except ProviderError:
                    rows.append(_health_row(provider, credential_required=True, detected=True, status="SCHEMA_CHANGED", endpoint=endpoint, tested_at=timestamp, http_status=response.status_code, notes="Census health query returned a non-JSON or unsupported response envelope."))
                    continue
                valid = classify_census_payload(payload) == "OK"
            else:
                response = http.request("GET", endpoint, params={"api_token": value, "fmt": "json"})
                payload = response_json(response)
                valid = isinstance(payload, Mapping) and "close" in payload
            status = "OK" if valid else "SCHEMA_CHANGED"
            rows.append(_health_row(provider, credential_required=required, detected=True, status=status, endpoint=endpoint, tested_at=timestamp, http_status=response.status_code, entitlement="USABLE" if status == "OK" else "UNKNOWN", notes="Small connectivity/schema request completed."))
        except ProviderError as exc:
            status = _status_from_error(exc)
            rows.append(_health_row(provider, credential_required=required, detected=True, status=status, endpoint=endpoint, tested_at=timestamp, http_status=exc.status_code, rate_limit="OBSERVED" if status == "RATE_LIMITED" else "NOT_OBSERVED", notes=f"Request failed safely: {type(exc).__name__}."))
    return pd.DataFrame(rows, columns=HEALTH_COLUMNS)


def _source_audit(
    health: pd.DataFrame,
    *,
    as_of: date,
    retrieved_at: str,
    universe_status: str,
    yahoo_status: str,
) -> pd.DataFrame:
    health_map = dict(zip(health["provider"], health["connectivity_status"]))
    rows = [
        ("current_ndx_universe", "Nasdaq", "Tier 1", "OFFICIAL_CURRENT", universe_status, "CURRENT_ONLY", False, universe_status == "OK", "Official endpoint; current membership is never backfilled historically."),
        ("sec_ticker_cik", "SEC", "Tier 1", "OFFICIAL_MAPPING", health_map.get("SEC", "DEFERRED"), "PIT_SAFE", False, True, "Requires current universe and SEC_USER_AGENT."),
        ("sec_fundamentals", "SEC", "Tier 1", "PRIMARY_REPORTED_FUNDAMENTALS", health_map.get("SEC", "DEFERRED"), "PIT_SAFE_WHEN_ACCEPTED_OR_FILED", False, True, "accepted_at preferred; filing_date fallback."),
        ("earnings_calendar", "Alpha Vantage", "Tier 2", "SECONDARY_EARNINGS_CALENDAR", health_map.get("Alpha Vantage", "DEFERRED"), "CURRENT_ONLY", False, True, "Date precision retained; exact time is never invented."),
        ("earnings_estimates", "Alpha Vantage", "Tier 2", "EXPECTATIONS_AUDIT", health_map.get("Alpha Vantage", "DEFERRED"), "UNCLEAR_PIT", False, True, "Historical estimate vintages require validation before Pass 2."),
        ("live_equities", "Finnhub", "Tier 2", "LIVE_CANDIDATE", health_map.get("Finnhub", "DEFERRED"), "CURRENT_ONLY", False, True, "Realtime entitlement must be observed, not inferred."),
        ("live_nq_qqq", "Yahoo", "Tier 3", "AUXILIARY", yahoo_status, "CURRENT_ONLY", False, True, "Never labeled REALTIME_ENTITLED."),
        ("macro_actuals", "FRED", "Tier 1", "REUSED_EXISTING", health_map.get("FRED", "DEFERRED"), "EXISTING_GOVERNED_PIPELINE", True, True, "Existing FRED/ALFRED infrastructure is reused."),
        ("energy_actuals", "EIA", "Tier 1", "REUSED_EXISTING", health_map.get("EIA", "DEFERRED"), "EXISTING_GOVERNED_PIPELINE", True, True, "Existing EIA infrastructure is reused."),
        ("official_macro_schedules", "BLS/BEA/Federal Reserve/EIA/Census", "Tier 1", "OFFICIAL_SCHEDULE", "DEFERRED", "SCHEDULE_ONLY", False, True, "Schema implemented; unavailable providers remain explicit and consensus stays null."),
        ("valuation", "Unapproved", "N/A", "AUDIT_ONLY", "UNAVAILABLE", "CURRENT_ONLY", False, False, "No historical forward valuation is constructed from current estimates."),
    ]
    result = pd.DataFrame(
        [
            {
                "dataset": dataset, "provider": provider, "source_tier": tier,
                "source_role": role, "availability_status": status,
                "point_in_time_status": pit,
                "historical_research_allowed": historical,
                "current_dashboard_allowed": current,
                "as_of_date": as_of.isoformat(), "retrieved_at": retrieved_at,
                "notes": notes,
            }
            for dataset, provider, tier, role, status, pit, historical, current, notes in rows
        ],
        columns=SOURCE_AUDIT_COLUMNS,
    )
    usable_statuses = {"OK", "AUXILIARY", "PROXY_QQQ_CURRENT"}
    result.loc[~result["availability_status"].isin(usable_statuses), "current_dashboard_allowed"] = False
    return result


def _render_report(handoff: Mapping[str, Any]) -> str:
    provider_lines = [f"- {name}: `{details['status']}`" for name, details in handoff["providers"].items()]
    usable = handoff["usable_pit_features"] or ["None in this run"]
    current = handoff["current_only_features"] or ["None validated in this run"]
    deferred = handoff["deferred_features"] or ["None"]
    lines = [
        "# NQ Part 2 Pass 1 — Data Audit",
        "",
        "## 1. Objective",
        "",
        "Acquire, normalize, validate, and audit the data that Part 2 Pass 2 may use. No predictive relationship study, score, scenario, or trading signal is produced.",
        "",
        "## 2. Providers tested",
        "",
        *provider_lines,
        "",
        "## 3. Current NDX universe",
        "",
        f"Current constituents acquired: {handoff['current_ndx_constituent_count']}. Official weight coverage: {handoff['official_weight_coverage_pct']:.1f}%.",
        "",
        "## 4. SEC coverage",
        "",
        f"Company coverage: {handoff['sec_company_coverage_pct']:.1f}%. Mapping and companyfacts collection fail closed when the current universe or SEC_USER_AGENT is unavailable.",
        "",
        "## 5. Earnings / estimates coverage",
        "",
        f"Alpha Vantage symbol coverage: {handoff['alpha_vantage_symbol_coverage']}; remaining queue: {handoff['alpha_vantage_remaining_queue']}.",
        "",
        "## 6. Point-in-time audit",
        "",
        "SEC accepted_at is preferred and filing_date is the fallback. Unresolved availability is not backtest-allowed. Estimate fields remain UNCLEAR_PIT unless their historical vintage is validated.",
        "",
        "## 7. Earnings calendar",
        "",
        f"Normalized earnings events: {handoff['earnings_calendar_coverage']}. Date-only announcements remain DATE_ONLY; no time is invented.",
        "",
        "## 8. Economic calendar backbone",
        "",
        f"Status: `{handoff['macro_event_calendar_backbone_status']}`. Consensus is null when an approved provider is unavailable.",
        "",
        "## 9. Live data capability",
        "",
        f"Finnhub: `{handoff['finnhub_entitlement_status']}`. Yahoo NQ: `{handoff['yahoo_nq_status']}` and always AUXILIARY.",
        "",
        "## 10. Survivorship limitations",
        "",
        f"Historical membership: `{handoff['historical_membership_status']}`. Current constituents cannot be used for historical index aggregation.",
        "",
        "## 11. Feature availability matrix",
        "",
        f"Usable PIT: {', '.join(usable)}. Current-only: {', '.join(current)}. Deferred/unavailable: {', '.join(deferred)}.",
        "",
        "## 12. API/rate-limit constraints",
        "",
        "Missing credentials and network-policy denials are recorded in provider health. Alpha Vantage uses a persistent queue and a default 20-request daily budget.",
        "",
        "## 13. What Pass 2 may safely analyze",
        "",
        "Only features marked USABLE_PIT with sufficient company and point-in-time membership coverage. No such index-wide study is authorized by this run.",
        "",
        "## 14. Deferred items",
        "",
        "Historical NDX membership/weights, unverified estimate vintages, official schedule downloads blocked by runtime policy, Finnhub entitlement testing, and exact futures execution/P&L remain deferred.",
        "",
        "## 15. Pass 2 readiness",
        "",
        f"`{str(handoff['ready_for_part2_pass2']).lower()}` — {handoff['pass2_readiness_reason']}",
    ]
    return "\n".join(lines) + "\n"


def _cached_json(path: Path) -> Mapping[str, Any] | None:
    if not path.exists():
        return None
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return value if isinstance(value, Mapping) else None


def collect_sec_fundamentals(
    universe: pd.DataFrame,
    *,
    config: Mapping[str, Any],
    user_agent: str,
    client: HttpClient,
    as_of: date,
    retrieved_at: str,
    cache_root: Path,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Collect cached/current SEC mapping and companyfacts for a governed universe."""

    mapping_columns = ["ticker", "cik", "company_name", "mapping_source", "retrieved_at"]
    if universe.empty:
        return pd.DataFrame(columns=mapping_columns), pd.DataFrame(columns=FUNDAMENTAL_COLUMNS)
    provider = SecEdgarProvider(user_agent, client=client)
    mapping_cache = cache_root / "company_tickers.json"
    mapping_payload = _cached_json(mapping_cache)
    if mapping_payload is None:
        mapping_payload = provider.get_json(config["sec"]["ticker_mapping_url"])
        atomic_json(mapping_payload, mapping_cache)
    all_mappings = parse_sec_ticker_mapping(mapping_payload, retrieved_at=retrieved_at).rename(columns={"ticker": "sec_ticker"})
    members = universe[["ticker"]].copy()
    members["sec_ticker"] = members["ticker"].map(normalize_ticker)
    mappings = members.merge(all_mappings, on="sec_ticker", how="left").drop(columns="sec_ticker")
    mappings = mappings[mapping_columns]

    collected: list[pd.DataFrame] = []
    for mapping in mappings.dropna(subset=["cik"]).itertuples(index=False):
        fact_cache = cache_root / "companyfacts" / f"CIK{mapping.cik}.json"
        payload = _cached_json(fact_cache)
        if payload is None:
            url = config["sec"]["companyfacts_url_template"].format(cik10=mapping.cik)
            try:
                payload = provider.get_json(url)
                atomic_json(payload, fact_cache)
            except ProviderError:
                continue
        normalized = normalize_companyfacts(
            payload,
            ticker=mapping.ticker,
            aliases=config["sec"]["concept_aliases"],
            retrieved_at=retrieved_at,
        )
        if not normalized.empty:
            normalized["ticker"] = mapping.ticker
            collected.append(normalized)
    if not collected:
        return mappings, pd.DataFrame(columns=FUNDAMENTAL_COLUMNS)
    reported = pd.concat(collected, ignore_index=True)
    available = pd.to_datetime(reported["available_at"], errors="coerce", utc=True)
    cutoff = pd.Timestamp(as_of.isoformat(), tz="UTC") + pd.offsets.Day(1)
    reported = reported.loc[available.lt(cutoff)].reset_index(drop=True)
    derived = derive_free_cash_flow(reported)
    fundamentals = pd.concat([reported, derived], ignore_index=True)
    fundamentals = fundamentals.sort_values(
        ["ticker", "normalized_metric", "period_end", "available_at"]
    ).reset_index(drop=True)
    return mappings, fundamentals


def build_sec_coverage(
    universe: pd.DataFrame,
    mappings: pd.DataFrame,
    fundamentals: pd.DataFrame,
) -> pd.DataFrame:
    columns = ["ticker", "cik", "mapping_status", "sec_observation_count", "metric_count", "coverage_status", "notes"]
    rows = []
    for member in universe.itertuples(index=False):
        mapping = mappings.loc[mappings["ticker"].eq(member.ticker)] if not mappings.empty else pd.DataFrame()
        company = fundamentals.loc[fundamentals["ticker"].eq(member.ticker)] if not fundamentals.empty else pd.DataFrame()
        cik = mapping.iloc[0]["cik"] if not mapping.empty and pd.notna(mapping.iloc[0]["cik"]) else ""
        rows.append({
            "ticker": member.ticker, "cik": cik,
            "mapping_status": "MAPPED" if cik else "UNMAPPED",
            "sec_observation_count": len(company),
            "metric_count": company["normalized_metric"].nunique() if not company.empty else 0,
            "coverage_status": "AVAILABLE" if not company.empty else "UNAVAILABLE",
            "notes": "Point-in-time use requires accepted_at or filing_date.",
        })
    return pd.DataFrame(rows, columns=columns)


def assess_part2_readiness(
    *,
    current_universe_available: bool,
    sec_company_coverage_pct: float,
    usable_company_pit_feature_count: int,
    historical_membership_available: bool,
) -> dict[str, bool]:
    company_ready = bool(
        current_universe_available
        and sec_company_coverage_pct >= 80.0
        and usable_company_pit_feature_count >= 3
    )
    historical_ready = bool(company_ready and historical_membership_available)
    return {
        "ready_for_company_level_part2_pass2": company_ready,
        "ready_for_historical_ndx_aggregate_part2_pass2": historical_ready,
        "ready_for_part2_pass2": company_ready or historical_ready,
    }


def run_part2_pass1(
    *,
    as_of: date,
    config_path: Path = DEFAULT_CONFIG,
    client: HttpClient | None = None,
    timestamp: str | None = None,
    enable_live_network: bool = True,
) -> dict[str, Any]:
    config = load_part2_config(config_path)
    load_provider_environment()
    now = timestamp or utc_now()
    http = client or HttpClient(attempts=2, timeout=20)
    paths = {key: ROOT / value for key, value in config["outputs"].items() if key != "report"}
    report_path = ROOT / config["outputs"]["report"]
    for path in paths.values():
        path.mkdir(parents=True, exist_ok=True)

    health = run_provider_health(client=http, tested_at=now)
    health_path = paths["input_root"] / "part2_provider_health.csv"
    atomic_csv(health, health_path)

    universe_status = "NETWORK_FAILED"
    universe_note = "Official and governed proxy universe sources were unavailable."
    universe_provider = NasdaqUniverseProvider(
        config["universe"]["official_url"],
        fallback_url=config["universe"]["official_html_fallback_url"],
        proxy_url=config["alpha_vantage"]["base_url"],
        alpha_vantage_api_key=os.getenv("ALPHAVANTAGE_API_KEY", ""),
        client=http,
    )
    try:
        universe = universe_provider.fetch(as_of)
        source_role = str(universe.iloc[0]["source_role"])
        if source_role == "PROXY_QQQ_HOLDINGS":
            universe_status = "PROXY_QQQ_CURRENT"
            universe_note = "Current QQQ holdings proxy acquired; official NDX membership remains unavailable."
        else:
            universe_status, universe_note = "OK", "Official current membership acquired."
    except ProviderError as exc:
        universe = empty_universe()
        if exc.status_code in {401, 403}:
            universe_status = "ENTITLEMENT_LIMITED"
        universe_note = f"Official Nasdaq and QQQ proxy acquisition failed safely: {type(exc).__name__}. No membership was fabricated."
    universe_path = paths["result_root"] / "current_ndx_universe.csv"
    atomic_csv(universe, universe_path)
    proxy_exclusions_path = paths["result_root"] / "qqq_proxy_exclusions.csv"
    atomic_csv(universe_provider.proxy_exclusions, proxy_exclusions_path)

    mappings = pd.DataFrame(columns=["ticker", "cik", "company_name", "mapping_source", "retrieved_at"])
    fundamentals = pd.DataFrame(columns=FUNDAMENTAL_COLUMNS)
    sec_user_agent = os.getenv("SEC_USER_AGENT", "").strip()
    if not universe.empty and sec_user_agent:
        try:
            mappings, fundamentals = collect_sec_fundamentals(
                universe,
                config=config,
                user_agent=sec_user_agent,
                client=http,
                as_of=as_of,
                retrieved_at=now,
                cache_root=ROOT / config["sec"]["cache_root"],
            )
        except ProviderError:
            mappings = pd.DataFrame(columns=["ticker", "cik", "company_name", "mapping_source", "retrieved_at"])
            fundamentals = pd.DataFrame(columns=FUNDAMENTAL_COLUMNS)
    fundamental_path = paths["fundamental_root"] / "sec_fundamentals_long.csv"
    atomic_csv(fundamentals, fundamental_path)
    mapping_path = paths["fundamental_root"] / "sec_ticker_cik_mapping.csv"
    atomic_csv(mappings, mapping_path)
    current_features = build_current_fundamental_snapshot(fundamentals, universe)
    atomic_csv(current_features, paths["fundamental_root"] / "current_fundamental_features.csv")
    atomic_csv(current_features, paths["result_root"] / "current_fundamental_snapshot.csv")

    coverage = build_sec_coverage(universe, mappings, fundamentals)
    atomic_csv(coverage, paths["result_root"] / "fundamental_coverage.csv")

    alpha_queue = AlphaVantageQueue(ROOT / config["alpha_vantage"]["queue_path"], daily_budget=int(config["alpha_vantage"]["daily_budget"]))
    calendar = normalize_earnings_calendar_csv("", allowed_symbols=set(), retrieved_at=now)
    reported_earnings = pd.DataFrame(columns=REPORTED_EARNINGS_COLUMNS)
    current_estimates = pd.DataFrame(columns=CURRENT_ESTIMATE_COLUMNS)
    events = pd.DataFrame(columns=EVENT_COLUMNS)
    metrics = pd.DataFrame(columns=EVENT_METRIC_COLUMNS)
    alpha_key = os.getenv("ALPHAVANTAGE_API_KEY", "").strip()
    if not universe.empty and alpha_key:
        endpoint = config["alpha_vantage"]["base_url"]
        try:
            response = http.request("GET", endpoint, params={"function": "EARNINGS_CALENDAR", "horizon": config["alpha_vantage"]["earnings_calendar_horizon"], "apikey": alpha_key})
            status = classify_alpha_payload(response.text)
            if status == "OK":
                calendar = normalize_earnings_calendar_csv(response.text, allowed_symbols=set(universe["ticker"]), retrieved_at=now)
        except ProviderError:
            calendar = normalize_earnings_calendar_csv("", allowed_symbols=set(), retrieved_at=now)
        reported_earnings, current_estimates = collect_alpha_symbol_queue(
            alpha_queue,
            endpoint=endpoint,
            api_key=alpha_key,
            cache_root=ROOT / config["alpha_vantage"]["cache_root"],
            as_of=as_of,
            client=http,
            retrieved_at=now,
            symbols=universe["ticker"].tolist(),
        )
    elif not universe.empty:
        alpha_queue.sync_symbols(universe["ticker"].tolist())

    calendar_events = normalize_earnings_events(calendar.to_dict("records"), now)
    reported_records = reported_earnings.to_dict("records")
    for record in reported_records:
        record.update({
            "company": "",
            "source_role": "SECONDARY_REPORTED_EARNINGS",
            "source_identifier": f"{record['symbol']}:{record['fiscal_period']}:{record['report_date']}",
            "quality_status": "OK",
        })
    reported_events = normalize_earnings_events(reported_records, now)
    events = pd.concat([calendar_events, reported_events], ignore_index=True)
    if not events.empty:
        events = events.drop_duplicates("event_id", keep="last").sort_values(["scheduled_date", "event_id"]).reset_index(drop=True)
    metric_rows: list[dict[str, Any]] = []
    if not reported_earnings.empty:
        event_lookup = {
            (row.symbol, row.fiscal_period, row.scheduled_date): row.event_id
            for row in reported_events.itertuples(index=False)
        }
        for row in reported_earnings.itertuples(index=False):
            event_id = event_lookup.get((row.symbol, row.fiscal_period, row.report_date))
            if not event_id or row.reported_eps is None:
                continue
            metric = normalize_event_metric(
                event_id=event_id,
                metric_name="EPS",
                unit="USD/share",
                source="Alpha Vantage EARNINGS",
                available_at=row.available_at,
                actual=row.reported_eps,
                consensus=row.estimated_eps,
                consensus_approved=row.estimated_eps is not None,
            )
            if row.raw_surprise is not None:
                metric["raw_surprise"] = row.raw_surprise
            if row.surprise_pct is not None:
                metric["surprise_pct"] = row.surprise_pct
            metric_rows.append(metric)
    metrics = pd.DataFrame(metric_rows, columns=EVENT_METRIC_COLUMNS)
    atomic_csv(events, paths["event_root"] / "events.csv")
    atomic_csv(metrics, paths["event_root"] / "event_metrics.csv")
    atomic_csv(calendar, paths["event_root"] / "earnings_calendar.csv")
    event_coverage_rows = []
    for ticker in universe["ticker"].tolist() if not universe.empty else []:
        company_events = events.loc[events["symbol"].eq(ticker)] if not events.empty else pd.DataFrame()
        dates = pd.to_datetime(company_events["scheduled_date"], errors="coerce") if not company_events.empty else pd.Series(dtype="datetime64[ns]")
        event_coverage_rows.append({
            "ticker": ticker,
            "event_count": len(company_events),
            "historical_event_count": int(dates.dt.date.le(as_of).sum()) if not dates.empty else 0,
            "upcoming_event_count": int(dates.dt.date.gt(as_of).sum()) if not dates.empty else 0,
            "coverage_status": "AVAILABLE" if not company_events.empty else "UNAVAILABLE",
            "notes": "Exact release time is not invented.",
        })
    event_coverage = pd.DataFrame(event_coverage_rows, columns=["ticker", "event_count", "historical_event_count", "upcoming_event_count", "coverage_status", "notes"])
    atomic_csv(event_coverage, paths["result_root"] / "earnings_event_coverage.csv")

    current_features = augment_snapshot_with_alpha(
        build_current_fundamental_snapshot(fundamentals, universe),
        reported_earnings=reported_earnings,
        current_estimates=current_estimates,
    )
    atomic_csv(current_features, paths["fundamental_root"] / "current_fundamental_features.csv")
    atomic_csv(current_features, paths["result_root"] / "current_fundamental_snapshot.csv")

    yahoo_quotes: list[Mapping[str, Any]] = []
    yahoo_status = "DEFERRED"
    if enable_live_network:
        provider = YahooAuxiliaryProvider(poll_seconds=60)
        for symbol in ("NQ=F", "QQQ"):
            try:
                yahoo_quotes.append(provider.poll(symbol))
            except Exception:
                pass
        yahoo_status = "AUXILIARY" if any(quote["symbol"] == "NQ=F" for quote in yahoo_quotes) else "NETWORK_FAILED"
    live_status = {
        "as_of": as_of.isoformat(),
        "tested_at": now,
        "Finnhub": {"status": "KEY_MISSING" if not credential_detected("FINNHUB_API_KEY") else "UNKNOWN", "symbols_tested": ["AAPL", "MSFT", "NVDA"]},
        "Yahoo": {"status": yahoo_status, "source_role": "AUXILIARY", "realtime_claim": "AUXILIARY", "symbols": [quote["symbol"] for quote in yahoo_quotes]},
        "CQG": {"status": "INTERFACE_ONLY", "credentials_configured": False},
    }
    atomic_json(live_status, paths["result_root"] / "live_provider_status.json")
    atomic_json(yahoo_quotes, paths["live_cache_root"] / "latest_quotes.json")
    atomic_json(live_status, paths["live_cache_root"] / "provider_status.json")
    atomic_json([], paths["live_cache_root"] / "latest_earnings_events.json")
    atomic_json([], paths["live_cache_root"] / "latest_event_calendar.json")

    source_audit = _source_audit(health, as_of=as_of, retrieved_at=now, universe_status=universe_status, yahoo_status=yahoo_status)
    source_audit.loc[source_audit["dataset"].eq("current_ndx_universe"), "notes"] = universe_note
    if not universe.empty:
        source_audit.loc[
            source_audit["dataset"].eq("current_ndx_universe"), "source_role"
        ] = universe.iloc[0]["source_role"]
    atomic_csv(source_audit, paths["input_root"] / "part2_source_audit.csv")
    features = feature_audit(
        config["feature_candidates"], fundamentals=fundamentals,
        universe_count=len(universe), alpha_available=credential_detected("ALPHAVANTAGE_API_KEY"),
        reported_earnings=reported_earnings,
        current_estimates=current_estimates,
    )
    atomic_csv(features, paths["input_root"] / "part2_feature_audit.csv")

    providers = {row.provider: {"status": row.connectivity_status} for row in health.itertuples(index=False)}
    providers["Nasdaq"] = {"status": universe_status}
    providers["Yahoo"] = {"status": yahoo_status}
    usable = features.loc[features["status"].eq("USABLE_PIT"), "feature"].tolist()
    current_only = features.loc[features["status"].eq("CURRENT_ONLY"), "feature"].tolist()
    unclear = features.loc[features["status"].eq("UNCLEAR_PIT"), "feature"].tolist()
    deferred = features.loc[features["status"].isin(["UNAVAILABLE", "DEFERRED_SURVIVORSHIP", "PARTIAL_COVERAGE"]), "feature"].tolist()
    universe_source = str(universe.iloc[0]["source_role"]) if not universe.empty else "UNAVAILABLE"
    official_membership = universe_source in {"OFFICIAL_CURRENT", "OFFICIAL_CURRENT_HTML"}
    proxy_available = universe_source == "PROXY_QQQ_HOLDINGS"
    official_weight_mask = universe["weight_type"].eq("OFFICIAL_NDX_WEIGHT") if not universe.empty else pd.Series(dtype=bool)
    proxy_weight_mask = universe["weight_type"].eq("PROXY_QQQ_WEIGHT") if not universe.empty else pd.Series(dtype=bool)
    sec_company_pct = float(coverage["coverage_status"].eq("AVAILABLE").mean() * 100) if not coverage.empty else 0.0
    sec_mapping_pct = float(coverage["mapping_status"].eq("MAPPED").mean() * 100) if not coverage.empty else 0.0
    sec_metric_coverage = {
        metric: float(fundamentals.loc[fundamentals["normalized_metric"].eq(metric), "ticker"].nunique() / len(universe) * 100)
        for metric in sorted(fundamentals["normalized_metric"].dropna().unique())
    } if not fundamentals.empty and not universe.empty else {}
    readiness = assess_part2_readiness(
        current_universe_available=not universe.empty,
        sec_company_coverage_pct=sec_company_pct,
        usable_company_pit_feature_count=len(usable),
        historical_membership_available=False,
    )
    readiness_reason = (
        "Company-level PIT studies may proceed; historical NDX aggregate research remains blocked."
        if readiness["ready_for_company_level_part2_pass2"]
        else "Sufficient current-universe SEC PIT company coverage was not acquired; historical membership/weights also remain unavailable."
    )
    handoff = {
        "part": 2, "pass": 1, "status": "COMPLETE_WITH_LIMITATIONS" if readiness["ready_for_company_level_part2_pass2"] else "COMPLETE_WITH_BLOCKERS",
        "as_of": as_of.isoformat(), "providers": providers,
        "current_ndx_constituent_count": len(universe),
        "current_universe_available": not universe.empty,
        "current_universe_source": universe_source,
        "current_universe_status": universe_status,
        "official_ndx_membership_available": official_membership,
        "official_ndx_weights_available": bool(official_weight_mask.any()),
        "proxy_current_universe_available": proxy_available,
        "historical_membership_available": False,
        "raw_proxy_holding_count": universe_provider.raw_proxy_holding_count,
        "filtered_proxy_security_count": len(universe) if proxy_available else 0,
        "proxy_weight_coverage_pct": float((proxy_weight_mask & universe["index_weight"].notna()).mean() * 100) if proxy_available else 0.0,
        "official_weight_coverage_pct": float((official_weight_mask & universe["index_weight"].notna()).mean() * 100) if official_membership else 0.0,
        "sec_mapping_coverage_pct": sec_mapping_pct,
        "sec_company_coverage_pct": sec_company_pct,
        "sec_metric_coverage": sec_metric_coverage,
        "alpha_vantage_symbol_coverage": len(alpha_queue.state["completed"]),
        "alpha_vantage_remaining_queue": len(alpha_queue.state["pending"]),
        "alpha_vantage_completed_symbols": len(alpha_queue.state["completed"]),
        "alpha_vantage_pending_symbols": len(alpha_queue.state["pending"]),
        "earnings_calendar_coverage": len(events.loc[events["event_category"].eq("EARNINGS")]) if not events.empty else 0,
        "historical_membership_status": config["governance"]["historical_membership_status"],
        "usable_pit_features": usable,
        "usable_company_level_pit_features": usable,
        "current_only_features": current_only,
        "unclear_pit_features": unclear, "deferred_features": deferred,
        "live_provider_status": live_status,
        "finnhub_entitlement_status": live_status["Finnhub"]["status"],
        "yahoo_nq_status": yahoo_status,
        "macro_event_calendar_backbone_status": "SCHEMA_READY_COLLECTION_DEFERRED",
        "survivorship_warnings": ["Current constituents cannot be used for historical index aggregation."],
        "rate_limit_warnings": ["Alpha Vantage queue is capped at 20 requests per day when a key becomes available."],
        "data_quality_warnings": [universe_note],
        **readiness,
        "pass2_readiness_reason": readiness_reason,
        "statistical_relationship_study_performed": False,
    }
    handoff_path = paths["result_root"] / "part2_pass1_handoff.json"
    atomic_json(handoff, handoff_path)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(_render_report(handoff), encoding="utf-8")

    config_paths = [config_path.resolve(), EVENT_CONFIG, LIVE_CONFIG]
    output_paths = [
        health_path, paths["input_root"] / "part2_source_audit.csv", paths["input_root"] / "part2_feature_audit.csv",
        universe_path, proxy_exclusions_path, paths["result_root"] / "fundamental_coverage.csv", paths["result_root"] / "current_fundamental_snapshot.csv",
        paths["result_root"] / "earnings_event_coverage.csv", paths["result_root"] / "live_provider_status.json", handoff_path,
        fundamental_path, mapping_path, paths["fundamental_root"] / "current_fundamental_features.csv",
        paths["event_root"] / "events.csv", paths["event_root"] / "event_metrics.csv", paths["event_root"] / "earnings_calendar.csv", report_path,
    ]
    input_paths = [ROOT / "analysis/nq/results/part1/part1_handoff.json"]
    manifest = {
        "part": 2, "pass": 1, "branch": _git("branch", "--show-current"),
        "git_commit": _git("rev-parse", "HEAD"), "run_timestamp": now,
        "as_of": as_of.isoformat(),
        "config_hashes": {_path_key(path): file_sha256(path) for path in config_paths},
        "input_hashes": {_path_key(path): file_sha256(path) for path in input_paths},
        "output_hashes": {_path_key(path): file_sha256(path) for path in output_paths},
        "provider_versions": {"yfinance": importlib.metadata.version("yfinance"), "requests": importlib.metadata.version("requests")},
        "runtime_versions": {"python": platform.python_version(), "pandas": importlib.metadata.version("pandas"), "pyyaml": importlib.metadata.version("PyYAML")},
        "secret_values_recorded": False,
        "scope": "Part 2 Pass 1 data/event/live infrastructure only; no relationship statistics, scores, scenarios, or signals",
    }
    manifest_path = paths["result_root"] / "part2_pass1_manifest.json"
    atomic_json(manifest, manifest_path)
    return {
        "health": health, "universe": universe, "mappings": mappings,
        "fundamentals": fundamentals, "events": events, "features": features,
        "live_status": live_status, "handoff": handoff, "manifest": manifest,
        "report_path": report_path, "manifest_path": manifest_path,
    }
