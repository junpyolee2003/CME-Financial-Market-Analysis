from datetime import date, timedelta
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd
import yaml

from src.nq.events import (
    convert_event_time,
    merge_event_updates,
    normalize_earnings_events,
    normalize_event_metric,
)
from src.nq.fundamentals import enforce_survivorship_guard, feature_audit
from src.nq.live import normalize_quote
from src.nq.part2_audit import (
    DEFAULT_CONFIG,
    assess_part2_readiness,
    collect_sec_fundamentals,
    classify_bls_payload,
    classify_census_http_error,
    classify_census_payload,
    file_sha256,
    run_part2_pass1,
    run_provider_health,
)
from src.nq.providers.alpha_vantage import (
    AlphaVantageQueue,
    classify_alpha_payload,
    collect_alpha_symbol_queue,
    normalize_earnings_calendar_csv,
)
from src.nq.providers.base import ProviderError, redact_secrets
from src.nq.providers.finnhub_live import FinnhubLiveProvider, classify_finnhub_entitlement
from src.nq.providers.ndx_universe import (
    NasdaqUniverseProvider,
    parse_nasdaq_html_universe,
    parse_qqq_etf_profile,
)
from src.nq.providers.sec_edgar import (
    RequestLimiter,
    derive_free_cash_flow,
    normalize_companyfacts,
    parse_sec_ticker_mapping,
    require_sec_user_agent,
)
from src.nq.providers.yahoo_live import YahooAuxiliaryProvider
from scripts.run_nq_live_feed import run_finnhub_live


ROOT = Path(__file__).resolve().parents[1]


class FakeResponse:
    def __init__(self, payload=None, *, status_code=200, text=None):
        self.payload = payload
        self.status_code = status_code
        self.text = text if text is not None else json.dumps(payload)
        self.headers = {"content-type": "application/json"}

    def json(self):
        if isinstance(self.payload, Exception):
            raise self.payload
        return self.payload


def companyfacts(cik: int, name: str):
    observation = {
        "start": "2025-01-01", "end": "2025-03-31", "val": 100.0,
        "accn": "0001", "fy": 2025, "fp": "Q1", "form": "10-Q",
        "filed": "2025-04-25", "accepted": "2025-04-25T20:00:00Z",
    }
    return {
        "cik": cik,
        "entityName": name,
        "facts": {"us-gaap": {
            "RevenueFromContractWithCustomerExcludingAssessedTax": {"units": {"USD": [observation]}},
            "NetCashProvidedByUsedInOperatingActivities": {"units": {"USD": [observation]}},
            "PaymentsToAcquirePropertyPlantAndEquipment": {"units": {"USD": [{**observation, "val": 25.0}]}},
        }},
    }


def universe_rows(count=100):
    return [
        {"symbol": f"NQ{i:03d}", "companyName": f"Nasdaq Company {i}"}
        for i in range(count)
    ]


def universe_html(count=100, *, include_weights=False, duplicate=False):
    rows = []
    for index in range(count):
        symbol = "NQ000" if duplicate and index == count - 1 else f"NQ{index:03d}"
        weight = f"<td>{100 / count:.4f}%</td>" if include_weights else ""
        rows.append(f"<tr><td>Nasdaq Company {index}</td><td>{symbol}</td>{weight}</tr>")
    weight_header = "<th>Weight (%)</th>" if include_weights else ""
    return (
        "<html><body><table><thead><tr><th>Company Name</th><th>Security Symbol</th>"
        f"{weight_header}</tr></thead><tbody>{''.join(rows)}</tbody></table></body></html>"
    )


def qqq_profile_payload(security_count=100):
    holdings = [
        {"symbol": f"Q{i:03d}", "description": f"QQQ Company {i}", "weight": str(1 / security_count)}
        for i in range(security_count)
    ]
    holdings.extend([
        {"symbol": "CASH", "description": "Cash and cash equivalents", "weight": "0"},
        {"symbol": "USD", "description": "Currency holding", "weight": "0"},
        {"symbol": "BAD SYMBOL", "description": "Aggregate placeholder", "weight": "0"},
    ])
    return {"net_assets": "1", "last_updated": "2026-10-02", "holdings": holdings}


def alpha_earnings_payload(symbol):
    return {
        "symbol": symbol,
        "quarterlyEarnings": [{
            "fiscalDateEnding": "2026-06-30", "reportedDate": "2026-07-25",
            "reportedEPS": "2.10", "estimatedEPS": "2.00", "surprise": "0.10",
            "surprisePercentage": "5.0", "reportTime": "post-market",
        }],
    }


def alpha_estimates_payload(symbol):
    return {
        "symbol": symbol,
        "quarterlyEarningsEstimates": [{
            "fiscalDateEnding": "2026-09-30", "estimatedEPS": "2.20",
            "estimatedRevenue": "1000000", "numberAnalysts": "20",
        }],
    }


class FakeClient:
    def request(self, method, url, **kwargs):
        params = kwargs.get("params", {})
        if "alphavantage" in url:
            if params.get("function") == "EARNINGS_CALENDAR":
                text = "symbol,name,reportDate,fiscalDateEnding,estimate,currency\nAAPL,Apple,2026-10-29,2026-09-30,2.1,USD\nMSFT,Microsoft,2026-10-28,2026-09-30,3.2,USD\n"
                return FakeResponse(text, text=text)
            return FakeResponse({"Global Quote": {"05. price": "100"}})
        if "finnhub" in url:
            return FakeResponse({"c": 100.0})
        if "stlouisfed" in url:
            return FakeResponse({"seriess": [{"id": "GDP"}]})
        if "eia.gov" in url:
            return FakeResponse({"response": {"routes": []}})
        if "bea.gov" in url:
            return FakeResponse({"BEAAPI": {"Results": {}}})
        if "bls.gov" in url:
            return FakeResponse({
                "status": "REQUEST_SUCCEEDED", "responseTime": 10, "message": [],
                "Results": {"series": [{"seriesID": "CUUR0000SA0", "data": [
                    {"year": "2025", "period": "M12", "periodName": "December", "value": "321.0"}
                ]}]},
            })
        if "census.gov" in url:
            return FakeResponse([["NAME", "B01001_001E", "us"], ["United States", "334914895", "1"]])
        if "eodhd" in url:
            return FakeResponse({"close": 100})
        if "nasdaq.com" in url:
            return FakeResponse({"data": {"rows": universe_rows()}})
        if "company_tickers" in url:
            return FakeResponse({
                "0": {"ticker": "AAPL", "cik_str": 320193, "title": "Apple Inc."},
                "1": {"ticker": "MSFT", "cik_str": 789019, "title": "Microsoft Corp."},
            })
        if "companyfacts" in url:
            return FakeResponse(companyfacts(320193 if "0000320193" in url else 789019, "Test Company"))
        raise AssertionError(f"unhandled fake URL: {url}")


class NQPart2Pass1Tests(unittest.TestCase):
    def test_secret_redaction(self):
        with patch.dict(os.environ, {"ALPHAVANTAGE_API_KEY": "secret-token"}):
            self.assertEqual(redact_secrets("failure secret-token"), "failure [REDACTED]")

    def test_provider_health_status_parser_is_mocked(self):
        environment = {
            "SEC_USER_AGENT": "Research test@example.com", "ALPHAVANTAGE_API_KEY": "a",
            "FINNHUB_API_KEY": "b", "FRED_API_KEY": "c", "EIA_API_KEY": "d",
            "BEA_API_KEY": "e", "BLS_API_KEY": "f", "CENSUS_API_KEY": "g", "EODHD_API_KEY": "h",
        }
        result = run_provider_health(client=FakeClient(), tested_at="2026-10-02T00:00:00+00:00", environ=environment)
        self.assertEqual(len(result), 9)
        self.assertTrue(result["connectivity_status"].eq("OK").all())

    def test_bls_v2_health_schema_and_auth_classification(self):
        valid = {
            "status": "REQUEST_SUCCEEDED", "message": [],
            "Results": {"series": [{"seriesID": "CUUR0000SA0", "data": [
                {"year": "2025", "period": "M12", "value": "321.0"}
            ]}]},
        }
        self.assertEqual(classify_bls_payload(valid), "OK")
        self.assertEqual(
            classify_bls_payload({"status": "REQUEST_FAILED", "message": ["Invalid registration key"]}),
            "AUTH_FAILED",
        )
        self.assertEqual(classify_bls_payload({"status": "REQUEST_SUCCEEDED", "Results": {}}), "SCHEMA_CHANGED")

    def test_census_health_schema_and_http_classification(self):
        payload = [["NAME", "B01001_001E", "us"], ["United States", "334914895", "1"]]
        self.assertEqual(classify_census_payload(payload), "OK")
        self.assertEqual(classify_census_payload([["NAME"], ["United States"]]), "SCHEMA_CHANGED")
        self.assertEqual(classify_census_http_error(403, "forbidden"), "AUTH_FAILED")
        self.assertEqual(classify_census_http_error(400, "invalid key argument"), "AUTH_FAILED")
        self.assertEqual(classify_census_http_error(400, "unknown variable"), "SCHEMA_CHANGED")

    def test_census_health_distinguishes_auth_network_and_schema_failures(self):
        environment = {
            "SEC_USER_AGENT": "Research test@example.com", "ALPHAVANTAGE_API_KEY": "a",
            "FINNHUB_API_KEY": "b", "FRED_API_KEY": "c", "EIA_API_KEY": "d",
            "BEA_API_KEY": "e", "BLS_API_KEY": "f", "CENSUS_API_KEY": "g", "EODHD_API_KEY": "h",
        }

        class CensusClient(FakeClient):
            def __init__(self, mode):
                self.mode = mode

            def request(self, method, url, **kwargs):
                if "census.gov" not in url:
                    return super().request(method, url, **kwargs)
                if self.mode == "auth":
                    return FakeResponse({"error": "invalid key"}, status_code=403, text="invalid key")
                if self.mode == "network":
                    raise ProviderError("connection failed")
                return FakeResponse([["unexpected"], ["value"]])

        expected = {"auth": "AUTH_FAILED", "network": "NETWORK_FAILED", "schema": "SCHEMA_CHANGED"}
        for mode, status in expected.items():
            with self.subTest(mode=mode):
                result = run_provider_health(client=CensusClient(mode), environ=environment)
                actual = result.loc[result["provider"].eq("Census"), "connectivity_status"].iloc[0]
                self.assertEqual(actual, status)

    def test_ndx_json_primary_is_used_when_valid(self):
        class Client:
            def __init__(self):
                self.urls = []

            def request(self, method, url, **kwargs):
                self.urls.append(url)
                return FakeResponse({"data": {"rows": universe_rows()}})

        client = Client()
        provider = NasdaqUniverseProvider("https://api.nasdaq.com/primary", fallback_url="https://indexes.nasdaq.com/fallback", client=client)
        frame = provider.fetch(date(2026, 10, 2))
        self.assertEqual(len(frame), 100)
        self.assertEqual(client.urls, ["https://api.nasdaq.com/primary"])
        self.assertTrue(frame["source_role"].eq("OFFICIAL_CURRENT").all())

    def test_ndx_json_failure_uses_official_html_fallback(self):
        class Client:
            def __init__(self):
                self.urls = []

            def request(self, method, url, **kwargs):
                self.urls.append(url)
                if "api.nasdaq.com" in url:
                    raise ProviderError("primary unavailable", status_code=503)
                return FakeResponse(text=universe_html())

        client = Client()
        provider = NasdaqUniverseProvider("https://api.nasdaq.com/primary", fallback_url="https://indexes.nasdaq.com/fallback", client=client)
        frame = provider.fetch(date(2026, 10, 2))
        self.assertEqual(len(frame), 100)
        self.assertEqual(frame.iloc[0].company_name, "Nasdaq Company 0")
        self.assertTrue(frame["source"].eq("Nasdaq Indexes NDX Weighting").all())
        self.assertTrue(frame["source_role"].eq("OFFICIAL_CURRENT_HTML").all())

    def test_ndx_html_unavailable_weights_remain_null(self):
        frame = parse_nasdaq_html_universe(universe_html(), as_of=date(2026, 10, 2), retrieved_at="x")
        self.assertTrue(frame["index_weight"].isna().all())
        self.assertTrue(frame["weight_type"].eq("OFFICIAL_WEIGHT_UNAVAILABLE").all())

    def test_ndx_html_explicit_percent_weights_are_parsed(self):
        frame = parse_nasdaq_html_universe(universe_html(include_weights=True), as_of=date(2026, 10, 2), retrieved_at="x")
        self.assertAlmostEqual(float(frame["index_weight"].sum()), 1.0)
        self.assertTrue(frame["weight_type"].eq("OFFICIAL_NDX_WEIGHT").all())

    def test_ndx_html_rejects_duplicates_and_malformed_tables(self):
        with self.assertRaisesRegex(ProviderError, "duplicate"):
            parse_nasdaq_html_universe(universe_html(duplicate=True), as_of=date(2026, 10, 2))
        with self.assertRaisesRegex(ProviderError, "missing Company Name/Security Symbol"):
            parse_nasdaq_html_universe("<table><tr><th>Other</th></tr><tr><td>x</td></tr></table>", as_of=date(2026, 10, 2))
        malformed = universe_html().replace("NQ000", "BAD TICKER", 1)
        with self.assertRaisesRegex(ProviderError, "malformed"):
            parse_nasdaq_html_universe(malformed, as_of=date(2026, 10, 2))

    def test_ndx_html_enforces_reasonable_count_and_current_only_use(self):
        for count in (94, 111):
            with self.subTest(count=count), self.assertRaisesRegex(ProviderError, "outside expected range"):
                parse_nasdaq_html_universe(universe_html(count), as_of=date(2026, 10, 2))
        frame = parse_nasdaq_html_universe(universe_html(95), as_of=date(2026, 10, 2))
        self.assertFalse(frame["historical_research_allowed"].any())
        self.assertTrue(frame["current_dashboard_allowed"].all())
        self.assertTrue(frame["historical_membership_status"].eq("DEFERRED_SURVIVORSHIP_RISK").all())

    def test_both_official_sources_fail_then_qqq_proxy_is_used(self):
        class Client:
            def __init__(self):
                self.functions = []

            def request(self, method, url, **kwargs):
                if "api.nasdaq.com" in url:
                    raise ProviderError("primary failed")
                if "indexes.nasdaq.com" in url:
                    return FakeResponse(text="<html><body>no constituent table</body></html>")
                self.functions.append(kwargs["params"]["function"])
                return FakeResponse(qqq_profile_payload())

        client = Client()
        provider = NasdaqUniverseProvider(
            "https://api.nasdaq.com/primary",
            fallback_url="https://indexes.nasdaq.com/fallback",
            proxy_url="https://www.alphavantage.co/query",
            alpha_vantage_api_key="test-key",
            client=client,
        )
        frame = provider.fetch(date(2026, 10, 2))
        self.assertEqual(provider.raw_proxy_holding_count, 103)
        self.assertEqual(len(frame), 100)
        self.assertEqual(len(provider.proxy_exclusions), 3)
        self.assertEqual(client.functions, ["ETF_PROFILE"])
        self.assertTrue(frame["source_role"].eq("PROXY_QQQ_HOLDINGS").all())

    def test_qqq_proxy_filters_placeholders_and_never_labels_official_weight(self):
        frame, exclusions, raw_count = parse_qqq_etf_profile(
            qqq_profile_payload(), as_of=date(2026, 10, 2), retrieved_at="x"
        )
        self.assertEqual((raw_count, len(frame), len(exclusions)), (103, 100, 3))
        self.assertEqual(set(exclusions["reason"]), {"NON_EQUITY_PLACEHOLDER", "MALFORMED_SYMBOL"})
        self.assertTrue(frame["weight_type"].eq("PROXY_QQQ_WEIGHT").all())
        self.assertFalse(frame["weight_type"].eq("OFFICIAL_NDX_WEIGHT").any())
        self.assertFalse(frame["historical_research_allowed"].any())

    def test_proxy_universe_feeds_cached_sec_collector(self):
        universe = pd.DataFrame({
            "ticker": ["AAPL", "MSFT"],
            "company_name": ["Apple", "Microsoft"],
            "source_role": ["PROXY_QQQ_HOLDINGS", "PROXY_QQQ_HOLDINGS"],
        })
        config = yaml.safe_load(DEFAULT_CONFIG.read_text())
        with tempfile.TemporaryDirectory() as temporary:
            mappings, fundamentals = collect_sec_fundamentals(
                universe,
                config=config,
                user_agent="Research test@example.com",
                client=FakeClient(),
                as_of=date(2026, 10, 2),
                retrieved_at="2026-10-02T00:00:00+00:00",
                cache_root=Path(temporary),
            )
        self.assertEqual(mappings["cik"].notna().sum(), 2)
        self.assertEqual(fundamentals["ticker"].nunique(), 2)
        self.assertIn("free_cash_flow", set(fundamentals["normalized_metric"]))

    def test_alpha_symbol_queue_executes_and_caches_without_extra_calls(self):
        class AlphaClient:
            def __init__(self):
                self.calls = []

            def request(self, method, url, **kwargs):
                function = kwargs["params"]["function"]
                symbol = kwargs["params"]["symbol"]
                self.calls.append((function, symbol))
                payload = alpha_earnings_payload(symbol) if function == "EARNINGS" else alpha_estimates_payload(symbol)
                return FakeResponse(payload)

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            queue = AlphaVantageQueue(root / "queue.json", daily_budget=20)
            client = AlphaClient()
            reported, estimates = collect_alpha_symbol_queue(
                queue,
                endpoint="https://www.alphavantage.co/query", api_key="key",
                cache_root=root / "cache", as_of=date(2026, 10, 2), client=client,
                retrieved_at="2026-10-02T00:00:00+00:00", symbols=["AAPL"],
            )
            self.assertEqual(len(client.calls), 2)
            self.assertEqual(queue.state["completed"], ["AAPL"])
            self.assertEqual(len(reported), 1)
            self.assertEqual(len(estimates), 1)
            cached_client = AlphaClient()
            collect_alpha_symbol_queue(
                queue,
                endpoint="https://www.alphavantage.co/query", api_key="key",
                cache_root=root / "cache", as_of=date(2026, 10, 2), client=cached_client,
                retrieved_at="2026-10-02T01:00:00+00:00", symbols=["AAPL"],
            )
            self.assertEqual(cached_client.calls, [])
            self.assertEqual(queue.state["usage"]["2026-10-02"], 2)

    def test_rate_limited_alpha_symbol_remains_pending(self):
        class RateLimitedClient:
            def request(self, method, url, **kwargs):
                return FakeResponse({"Note": "API rate limit reached"})

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            queue = AlphaVantageQueue(root / "queue.json", daily_budget=20)
            collect_alpha_symbol_queue(
                queue,
                endpoint="https://www.alphavantage.co/query", api_key="key",
                cache_root=root / "cache", as_of=date(2026, 10, 2), client=RateLimitedClient(),
                retrieved_at="2026-10-02T00:00:00+00:00", symbols=["AAPL"],
            )
            self.assertIn("AAPL", queue.state["pending"])
            self.assertNotIn("AAPL", queue.state["completed"])
            self.assertEqual(queue.state["status"]["AAPL"], "RATE_LIMITED")

    def test_finnhub_script_invokes_adapter_and_no_timestamp_is_not_realtime(self):
        class Adapter:
            def __init__(self):
                self.called = None

            def run_smoke_test(self, symbols, *, duration_seconds):
                self.called = (list(symbols), duration_seconds)
                return {"provider": "Finnhub", "classification": "UNKNOWN", "symbols": list(symbols), "quotes": [], "reconnect_attempts": 1}

        adapter = Adapter()
        result = run_finnhub_live("secret", ["AAPL", "MSFT", "NVDA"], 30, provider=adapter)
        self.assertEqual(adapter.called, (["AAPL", "MSFT", "NVDA"], 30))
        self.assertEqual(result["classification"], "UNKNOWN")
        self.assertEqual(classify_finnhub_entitlement(source_timestamp=None), "UNKNOWN")

    def test_proxy_allows_company_readiness_but_blocks_historical_aggregate(self):
        readiness = assess_part2_readiness(
            current_universe_available=True,
            sec_company_coverage_pct=85.0,
            usable_company_pit_feature_count=3,
            historical_membership_available=False,
        )
        self.assertTrue(readiness["ready_for_company_level_part2_pass2"])
        self.assertFalse(readiness["ready_for_historical_ndx_aggregate_part2_pass2"])
        with self.assertRaisesRegex(ValueError, "DEFERRED_SURVIVORSHIP_RISK"):
            enforce_survivorship_guard(historical_membership_available=False, operation="historical_index_aggregation")

    def test_sec_user_agent_is_required(self):
        with self.assertRaisesRegex(ProviderError, "SEC_USER_AGENT"):
            require_sec_user_agent("")

    def test_sec_request_limiter_waits(self):
        times = iter([0.0, 0.1, 0.5])
        sleeps = []
        limiter = RequestLimiter(2, clock=lambda: next(times), sleeper=sleeps.append)
        limiter.wait()
        limiter.wait()
        self.assertAlmostEqual(sleeps[0], 0.4)

    def test_ticker_to_cik_mapping(self):
        frame = parse_sec_ticker_mapping({"0": {"ticker": "BRK.B", "cik_str": 1067983, "title": "Berkshire"}}, retrieved_at="x")
        self.assertEqual(frame.iloc[0].ticker, "BRK-B")
        self.assertEqual(frame.iloc[0].cik, "0001067983")

    def test_sec_alias_and_accepted_at_pit_logic(self):
        aliases = {"revenue": ["RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues"]}
        frame = normalize_companyfacts(companyfacts(320193, "Apple"), ticker="AAPL", aliases=aliases, retrieved_at="x")
        self.assertEqual(frame.iloc[0].normalized_metric, "revenue")
        self.assertEqual(frame.iloc[0].xbrl_concept, aliases["revenue"][0])
        self.assertTrue(frame.iloc[0].point_in_time_safe)
        self.assertEqual(str(frame.iloc[0].available_at.date()), "2025-04-25")

    def test_no_availability_before_filing(self):
        payload = companyfacts(320193, "Apple")
        item = payload["facts"]["us-gaap"]["RevenueFromContractWithCustomerExcludingAssessedTax"]["units"]["USD"][0]
        item.pop("accepted")
        frame = normalize_companyfacts(payload, ticker="AAPL", aliases={"revenue": ["RevenueFromContractWithCustomerExcludingAssessedTax"]})
        self.assertEqual(str(frame.iloc[0].available_at.date()), "2025-04-25")
        self.assertGreater(frame.iloc[0].available_at.date(), frame.iloc[0].period_end.date())

    def test_fcf_derivation_requires_compatible_components(self):
        aliases = {
            "operating_cash_flow": ["NetCashProvidedByUsedInOperatingActivities"],
            "capital_expenditures": ["PaymentsToAcquirePropertyPlantAndEquipment"],
        }
        frame = normalize_companyfacts(companyfacts(320193, "Apple"), ticker="AAPL", aliases=aliases)
        fcf = derive_free_cash_flow(frame)
        self.assertEqual(len(fcf), 1)
        self.assertEqual(fcf.iloc[0].raw_value, 75.0)
        self.assertEqual(fcf.iloc[0].derivation_method, "operating_cash_flow_minus_capital_expenditures")

    def test_alpha_response_statuses(self):
        self.assertEqual(classify_alpha_payload(None), "SCHEMA_CHANGED")
        self.assertEqual(classify_alpha_payload({"Note": "API rate limit reached"}), "RATE_LIMITED")
        self.assertEqual(classify_alpha_payload({"Error Message": "bad key"}), "AUTH_FAILED")
        with self.assertRaisesRegex(ProviderError, "schema changed"):
            normalize_earnings_calendar_csv("unexpected,value\n1,2\n", allowed_symbols={"AAPL"})

    def test_alpha_queue_resume_and_daily_budget(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "queue.json"
            queue = AlphaVantageQueue(path, daily_budget=2)
            queue.add_symbols(["MSFT", "AAPL", "NVDA"])
            self.assertEqual(queue.next_batch(date(2026, 10, 2)), ["AAPL", "MSFT"])
            queue.mark_completed("AAPL", date(2026, 10, 2))
            resumed = AlphaVantageQueue(path, daily_budget=2)
            self.assertEqual(resumed.next_batch(date(2026, 10, 2)), ["MSFT"])
            self.assertIn("AAPL", resumed.state["completed"])

    def test_earnings_calendar_normalization(self):
        text = "symbol,name,reportDate,fiscalDateEnding,estimate,currency\nAAPL,Apple,2026-10-29,2026-09-30,2.1,USD\nOTHER,Other,2026-10-30,2026-09-30,1,USD\n"
        frame = normalize_earnings_calendar_csv(text, allowed_symbols={"AAPL"}, retrieved_at="x")
        self.assertEqual(frame.symbol.tolist(), ["AAPL"])
        self.assertEqual(frame.iloc[0].point_in_time_status, "CURRENT_ONLY")

    def test_earnings_time_precision_does_not_invent_time(self):
        frame = normalize_earnings_events([{"symbol": "AAPL", "report_date": "2026-10-29", "fiscal_period": "2026Q3"}], "2026-10-02T00:00:00Z")
        self.assertEqual(frame.iloc[0].time_precision, "DATE_ONLY")
        self.assertEqual(frame.iloc[0].scheduled_at_utc, "")

    def test_event_deduplication_and_rescheduling(self):
        old = normalize_earnings_events([{"symbol": "AAPL", "report_date": "2026-10-29", "fiscal_period": "Q3", "last_updated_at": "2026-10-01T00:00:00Z"}], "2026-10-01T00:00:00Z")
        new = normalize_earnings_events([{"symbol": "AAPL", "report_date": "2026-10-30", "fiscal_period": "Q3", "last_updated_at": "2026-10-02T00:00:00Z"}], "2026-10-02T00:00:00Z")
        merged = merge_event_updates(old, new)
        self.assertEqual(len(merged), 1)
        self.assertEqual(merged.iloc[0].status, "RESCHEDULED")
        self.assertIn("2026-10-29", merged.iloc[0].notes)
        self.assertEqual(merged.iloc[0].collected_at, "2026-10-01T00:00:00Z")

    def test_et_to_utc_to_kst_handles_dst(self):
        local, utc, kst = convert_event_time("2026-07-15 16:00", "America/New_York")
        self.assertIn("-04:00", local)
        self.assertIn("20:00:00+00:00", utc)
        self.assertIn("05:00:00+09:00", kst)

    def test_consensus_is_never_invented(self):
        metric = normalize_event_metric(event_id="x", metric_name="EPS", unit="USD/share", source="official", available_at="x", consensus=2.0, actual=2.1, consensus_approved=False)
        self.assertIsNone(metric["consensus"])
        self.assertEqual(metric["quality_status"], "CONSENSUS_UNAVAILABLE")

    def test_historical_constituent_survivorship_guard(self):
        with self.assertRaisesRegex(ValueError, "DEFERRED_SURVIVORSHIP_RISK"):
            enforce_survivorship_guard(historical_membership_available=False, operation="historical_index_aggregation")

    def test_finnhub_entitlement_classification(self):
        received = pd.Timestamp("2026-10-02T12:00:00Z")
        self.assertEqual(classify_finnhub_entitlement(source_timestamp=received - timedelta(seconds=5), received_at=received), "REALTIME_ENTITLED")
        self.assertEqual(classify_finnhub_entitlement(source_timestamp=received - timedelta(minutes=10), received_at=received), "DELAYED")
        self.assertEqual(classify_finnhub_entitlement(source_timestamp=None, entitlement_error=True), "ENTITLEMENT_BLOCKED")

    def test_finnhub_reconnect_backoff(self):
        attempts = {"count": 0}
        sleeps = []

        class Connection:
            def close(self): pass

        def connector(_):
            attempts["count"] += 1
            if attempts["count"] < 3:
                raise OSError("temporary")
            return Connection()

        provider = FinnhubLiveProvider("token", connector=connector, backoff=(1, 2), sleeper=sleeps.append)
        used = provider.run_with_reconnect(lambda: None)
        self.assertEqual(used, 3)
        self.assertEqual(sleeps, [1, 2])

    def test_yahoo_nq_is_auxiliary_and_never_realtime(self):
        frame = pd.DataFrame({"Close": [100.0, 101.0]}, index=pd.to_datetime(["2026-10-01", "2026-10-02"]))
        provider = YahooAuxiliaryProvider(poll_seconds=60, downloader=lambda *args, **kwargs: frame)
        quote = provider.poll("NQ=F", received_at="2026-10-02T12:00:00Z")
        self.assertEqual(quote["source_role"], "AUXILIARY")
        self.assertEqual(quote["realtime_claim"], "AUXILIARY")
        self.assertNotEqual(quote["realtime_claim"], "REALTIME_ENTITLED")

    def test_stale_quote_detection(self):
        quote = normalize_quote(symbol="AAPL", asset_type="US_EQUITY", price=100, previous_close=99, source="test", source_role="AUXILIARY", source_timestamp="2026-10-02T00:00:00Z", received_at="2026-10-02T00:10:00Z", realtime_claim="AUXILIARY", stale_after_seconds=180)
        self.assertEqual(quote["freshness_status"], "STALE")

    def test_deterministic_feature_audit(self):
        candidates = ["revenue_yoy", "forward_pe"]
        first = feature_audit(candidates, fundamentals=pd.DataFrame(columns=["normalized_metric", "ticker"]), universe_count=0, alpha_available=False)
        second = feature_audit(candidates, fundamentals=pd.DataFrame(columns=["normalized_metric", "ticker"]), universe_count=0, alpha_available=False)
        pd.testing.assert_frame_equal(first, second)
        self.assertEqual(first.loc[first["feature"].eq("forward_pe"), "status"].iloc[0], "UNAVAILABLE")

    def test_mocked_orchestration_writes_no_secrets_and_preserves_upstream(self):
        protected = [
            ROOT / "analysis/nq/results/part1/part1_handoff.json",
            ROOT / "analysis/nq/results/part1/part1_manifest.json",
            ROOT / "config/regime_baseline_v2.yaml",
            ROOT / "analysis/snapshots/frozen_monthly_regimes_2009_2025.csv",
        ]
        before = {path: file_sha256(path) for path in protected}
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            config = yaml.safe_load(DEFAULT_CONFIG.read_text())
            config["outputs"] = {
                "input_root": str(base / "inputs"), "result_root": str(base / "results"),
                "fundamental_root": str(base / "fundamentals"), "event_root": str(base / "events"),
                "live_cache_root": str(base / "live"), "report": str(base / "report.md"),
            }
            config["sec"]["cache_root"] = str(base / "sec_cache")
            config["alpha_vantage"]["queue_path"] = str(base / "alpha_queue.json")
            config["alpha_vantage"]["cache_root"] = str(base / "alpha_cache")
            config_path = base / "config.yaml"
            config_path.write_text(yaml.safe_dump(config, sort_keys=False), encoding="utf-8")
            secrets = {
                "SEC_USER_AGENT": "Research secret-user@example.com", "ALPHAVANTAGE_API_KEY": "alpha-secret",
                "FINNHUB_API_KEY": "finn-secret", "FRED_API_KEY": "fred-secret", "EIA_API_KEY": "eia-secret",
                "BEA_API_KEY": "bea-secret", "BLS_API_KEY": "bls-secret", "CENSUS_API_KEY": "census-secret", "EODHD_API_KEY": "eod-secret",
            }
            with patch.dict(os.environ, secrets, clear=False):
                result = run_part2_pass1(as_of=date(2026, 10, 2), config_path=config_path, client=FakeClient(), timestamp="2026-10-02T00:00:00+00:00", enable_live_network=False)
            manifest_text = result["manifest_path"].read_text()
            required_handoff_fields = {
                "current_universe_source", "current_universe_status", "raw_proxy_holding_count",
                "filtered_proxy_security_count", "proxy_weight_coverage_pct", "sec_mapping_coverage_pct",
                "sec_company_coverage_pct", "sec_metric_coverage", "earnings_calendar_coverage",
                "alpha_vantage_completed_symbols", "alpha_vantage_pending_symbols",
                "usable_company_level_pit_features", "current_only_features", "unclear_pit_features",
                "ready_for_company_level_part2_pass2", "ready_for_historical_ndx_aggregate_part2_pass2",
                "historical_membership_status", "finnhub_entitlement_status", "yahoo_nq_status",
            }
            self.assertTrue(required_handoff_fields.issubset(result["handoff"]))
            self.assertTrue(result["handoff"]["ready_for_part2_pass2"] is False)
            self.assertFalse(any(secret in manifest_text for secret in secrets.values()))
            self.assertFalse(result["handoff"]["statistical_relationship_study_performed"])
        after = {path: file_sha256(path) for path in protected}
        self.assertEqual(before, after)


if __name__ == "__main__":
    unittest.main()
