from datetime import date
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd
import yaml

from src.nq.fundamental_relationship import (
    COHORT,
    DEFAULT_CONFIG,
    EVENT_COLUMNS,
    FEATURES,
    HORIZONS,
    OUTCOME_COLUMNS,
    SURVIVORSHIP_STATUS,
    _normalize_events,
    add_event_day_sign_agreement,
    attach_forward_returns,
    build_fundamental_events,
    canonicalize_fundamentals,
    event_day_sensitivity,
    feature_value_diagnostics,
    primary_relationships,
    quintile_diagnostics,
    roll_sensitivity,
    rolling_stability,
    run_part2_pass2,
)
from src.nq.fundamentals import enforce_survivorship_guard
from src.nq.macro_relationship import benjamini_hochberg


ROOT = Path(__file__).resolve().parents[1]


def fundamental_row(
    *,
    ticker="AAPL",
    metric="revenue",
    fiscal_year=2020,
    fiscal_period="Q1",
    period_start="2020-01-01",
    period_end="2020-03-31",
    value=100.0,
    accepted="2020-04-25T20:00:00Z",
    filed="2020-04-25",
    form="10-Q",
    accession=None,
):
    return {
        "ticker": ticker, "cik": "0000320193", "company": f"{ticker} Company",
        "form": form, "fiscal_year": fiscal_year, "fiscal_period": fiscal_period,
        "period_start": period_start, "period_end": period_end,
        "filing_date": filed, "accepted_at": accepted,
        "available_at": period_end,
        "accession_number": accession or f"{ticker}-{fiscal_year}-{fiscal_period}-{metric}",
        "xbrl_concept": metric, "unit": "USD", "raw_value": value,
        "normalized_metric": metric, "source": "SEC EDGAR companyfacts",
        "source_role": "PRIMARY_REPORTED_FUNDAMENTALS",
        "point_in_time_safe": True, "backtest_allowed": True,
        "derivation_method": "REPORTED_XBRL", "retrieved_at": "2026-10-02T00:00:00Z",
    }


def raw_fcf_history(ticker="AAPL", count=7, start_year=2015):
    rows = []
    for offset in range(count):
        year = start_year + offset
        rows.append(fundamental_row(
            ticker=ticker, metric="free_cash_flow", fiscal_year=year,
            period_start=f"{year}-01-01", period_end=f"{year}-03-31",
            value=100 + offset * 10, accepted=f"{year}-04-25T20:00:00Z",
            filed=f"{year}-04-25",
        ))
    return rows


def synthetic_prices(start="2025-12-01", periods=25):
    dates = pd.bdate_range(start, periods=periods)
    return pd.DataFrame({"date": dates, "Close": np.linspace(100, 124, periods)})


def event_row(index, *, feature="revenue_yoy", ticker=None, signal_date=None, value=None):
    signal = pd.Timestamp(signal_date or (pd.Timestamp("2015-01-31") + pd.DateOffset(months=index)))
    ticker_value = ticker or f"T{index % 20:02d}"
    row = {column: "" for column in EVENT_COLUMNS}
    row.update({
        "event_id": f"event-{index}", "ticker": ticker_value, "company": ticker_value,
        "form": "10-Q", "fiscal_year": signal.year, "fiscal_period": "Q1",
        "period_start": signal - pd.offsets.Day(90), "period_end": signal - pd.offsets.Day(30),
        "filing_date": signal, "accepted_at": signal.tz_localize("UTC"),
        "available_at": signal.tz_localize("UTC"), "signal_date": signal,
        "accession_number": f"acc-{index}", "feature": feature,
        "raw_feature_value": float(index),
        "research_feature_value": float(value if value is not None else (index - 30) / 10),
        "normalization_method": "EXPANDING_WITHIN_TICKER_ROBUST_Z_PRIOR_ONLY",
        "normalization_history_n": 4, "normalization_clipped": False,
        "point_in_time_status": "PIT_SAFE",
        "backtest_allowed": True, "source": "SEC", "source_role": "PRIMARY_REPORTED_FUNDAMENTALS",
        "cohort_definition": COHORT, "historical_index_membership_claim": False,
        "survivorship_status": SURVIVORSHIP_STATUS,
    })
    return row


def panel_rows(count=60, *, feature="revenue_yoy", horizon=5, duplicate_values=False):
    rows = []
    for index in range(count):
        base = event_row(index, feature=feature, value=1.0 if duplicate_values else None)
        outcome = {column: base.get(column, np.nan) for column in OUTCOME_COLUMNS}
        outcome.update({
            "horizon_days": horizon, "forward_return": 0.002 * base["research_feature_value"] + (index % 3 - 1) * 0.001,
            "outcome_valid": True, "return_roll_suspect": index % 11 == 0,
            "volume_roll_suspect": index % 13 == 0,
        })
        rows.append(outcome)
    return pd.DataFrame(rows, columns=OUTCOME_COLUMNS)


class NQPart2Pass2Tests(unittest.TestCase):
    def test_accepted_at_controls_availability_not_period_end(self):
        row = fundamental_row(accepted="2020-05-01T15:30:00Z", filed="2020-04-30", period_end="2020-03-31")
        canonical, _, _, _ = canonicalize_fundamentals(pd.DataFrame([row]))
        self.assertEqual(canonical.iloc[0]["available_at"], pd.Timestamp("2020-05-01T15:30:00Z"))
        self.assertNotEqual(canonical.iloc[0]["available_at"].date(), canonical.iloc[0]["period_end"].date())

    def test_filing_date_is_conservative_fallback(self):
        row = fundamental_row(accepted="", filed="2020-04-30", period_end="2020-03-31")
        canonical, _, _, _ = canonicalize_fundamentals(pd.DataFrame([row]))
        self.assertEqual(canonical.iloc[0]["available_at"], pd.Timestamp("2020-04-30T00:00:00Z"))

    def test_duplicate_xbrl_aliases_do_not_create_duplicate_events(self):
        row = fundamental_row()
        duplicate = {**row, "xbrl_concept": "Revenues"}
        canonical, exclusions, _, _ = canonicalize_fundamentals(pd.DataFrame([row, duplicate]))
        self.assertEqual(len(canonical), 1)
        self.assertIn("DUPLICATE_XBRL_ALIAS", set(exclusions["reason"]))

    def test_repeated_disclosure_and_revision_are_audited_not_primary(self):
        original = fundamental_row(value=100, accession="original")
        repeated = fundamental_row(
            value=100, accession="repeat", accepted="2020-05-10T20:00:00Z", filed="2020-05-10",
        )
        revised = fundamental_row(
            value=110, accession="amendment", accepted="2020-06-01T20:00:00Z",
            filed="2020-06-01", form="10-Q/A",
        )
        canonical, exclusions, audit, stats = canonicalize_fundamentals(
            pd.DataFrame([revised, repeated, original])
        )
        self.assertEqual(len(canonical), 1)
        self.assertEqual(canonical.iloc[0]["raw_value"], 100)
        self.assertEqual(canonical.iloc[0]["accession_number"], "original")
        self.assertEqual(
            set(audit["classification"]),
            {"REPEATED_DISCLOSURE_SAME_VALUE", "LATER_REVISION_OR_RESTATEMENT"},
        )
        self.assertEqual(stats["repeated_disclosure_count"], 1)
        self.assertEqual(stats["revision_restatement_count"], 1)
        self.assertTrue(set(audit["classification"]).issubset(set(exclusions["reason"])))

    def test_comparable_fiscal_period_required_for_yoy(self):
        prior = fundamental_row(fiscal_year=2019, fiscal_period="FY", form="10-K", period_start="2019-01-01", period_end="2019-12-31", accepted="2020-02-20T00:00:00Z")
        current = fundamental_row(fiscal_year=2020, fiscal_period="Q1", form="10-Q")
        events, exclusions, _, _ = build_fundamental_events(pd.DataFrame([prior, current]), research_start=date(2009, 11, 1), research_end=date(2025, 12, 31), minimum_prior_history=0)
        self.assertFalse(events["feature"].eq("revenue_yoy").any())
        self.assertIn("INCOMPATIBLE_FISCAL_PERIOD", set(exclusions["reason"]))

    def test_fcf_requires_prevalidated_derived_metric(self):
        rows = [
            fundamental_row(metric="operating_cash_flow", value=100),
            fundamental_row(metric="capital_expenditures", value=25, period_end="2020-06-30"),
        ]
        events, _, _, _ = build_fundamental_events(pd.DataFrame(rows), research_start=date(2009, 11, 1), research_end=date(2025, 12, 31), minimum_prior_history=0)
        self.assertFalse(events["feature"].eq("free_cash_flow").any())

    def test_raw_fcf_uses_within_company_expanding_normalization(self):
        events, _, _, _ = build_fundamental_events(pd.DataFrame(raw_fcf_history()), research_start=date(2009, 11, 1), research_end=date(2025, 12, 31), minimum_prior_history=4)
        fcf = events.loc[events["feature"].eq("free_cash_flow")]
        self.assertTrue(fcf["normalization_method"].eq("EXPANDING_WITHIN_TICKER_ROBUST_Z_PRIOR_ONLY").all())
        self.assertTrue(fcf.iloc[:4]["research_feature_value"].isna().all())
        self.assertTrue(fcf.iloc[4:]["research_feature_value"].notna().all())

    def test_future_observation_does_not_change_earlier_normalized_value(self):
        base = pd.DataFrame([event_row(i, feature="free_cash_flow", ticker="AAPL", value=i + 1) for i in range(6)])
        first, _ = _normalize_events(base, minimum_prior_history=4)
        extended = pd.concat([base, pd.DataFrame([event_row(20, feature="free_cash_flow", ticker="AAPL", value=100)])], ignore_index=True)
        second, _ = _normalize_events(extended, minimum_prior_history=4)
        pd.testing.assert_series_equal(first["research_feature_value"], second.iloc[:len(first)]["research_feature_value"], check_names=False)

    def test_minimum_normalization_history_is_audited(self):
        base = pd.DataFrame([event_row(i, feature="free_cash_flow", ticker="AAPL", value=i + 1) for i in range(4)])
        normalized, exclusions = _normalize_events(base, minimum_prior_history=4)
        self.assertTrue(normalized["research_feature_value"].isna().all())
        self.assertTrue(exclusions["reason"].eq("INSUFFICIENT_NORMALIZATION_HISTORY").all())

    def test_robust_normalization_uses_mad_and_records_parameters(self):
        base = pd.DataFrame([event_row(i, feature="free_cash_flow", ticker="AAPL") for i in range(5)])
        base["raw_feature_value"] = [0, 1, 2, 3, 4]
        normalized, _ = _normalize_events(base, minimum_prior_history=4)
        row = normalized.iloc[4]
        self.assertEqual(row["normalization_scale_method"], "MAD_X_1.4826")
        self.assertAlmostEqual(row["normalization_center"], 1.5)
        self.assertAlmostEqual(row["normalization_scale"], 1.4826)
        self.assertAlmostEqual(row["research_feature_value"], 2.5 / 1.4826)

    def test_robust_normalization_uses_iqr_fallback(self):
        base = pd.DataFrame([event_row(i, feature="free_cash_flow", ticker="AAPL") for i in range(6)])
        base["raw_feature_value"] = [0, 0, 0, 1, 1, 2]
        normalized, _ = _normalize_events(base, minimum_prior_history=5)
        row = normalized.iloc[5]
        self.assertEqual(row["normalization_scale_method"], "IQR_DIV_1.349_FALLBACK")
        self.assertTrue(np.isfinite(row["research_feature_value"]))

    def test_insufficient_robust_variation_is_not_inferred(self):
        base = pd.DataFrame([event_row(i, feature="free_cash_flow", ticker="AAPL") for i in range(5)])
        base["raw_feature_value"] = [7, 7, 7, 7, 8]
        normalized, exclusions = _normalize_events(base, minimum_prior_history=4)
        self.assertTrue(pd.isna(normalized.iloc[4]["research_feature_value"]))
        self.assertEqual(normalized.iloc[4]["normalization_scale_method"], "INSUFFICIENT_ROBUST_VARIATION")
        self.assertIn("INSUFFICIENT_ROBUST_VARIATION", set(exclusions["reason"]))

    def test_extreme_robust_z_is_clipped_and_audited(self):
        base = pd.DataFrame([event_row(i, feature="free_cash_flow", ticker="AAPL") for i in range(5)])
        base["raw_feature_value"] = [0, 1, 2, 3, 1_000_000]
        normalized, exclusions = _normalize_events(base, minimum_prior_history=4)
        row = normalized.iloc[4]
        self.assertGreater(row["research_feature_value_unclipped"], 10)
        self.assertEqual(row["research_feature_value"], 10)
        self.assertTrue(row["normalization_clipped"])
        self.assertIn("ROBUST_Z_CLIPPED_FOR_INFERENCE", set(exclusions["reason"]))

    def test_shares_growth_remains_in_family_and_is_split_sensitive(self):
        prior = fundamental_row(
            metric="shares_outstanding", fiscal_year=2019, value=100, accession="shares-prior",
            period_start="2019-01-01", period_end="2019-03-31", accepted="2019-04-25T20:00:00Z",
            filed="2019-04-25",
        )
        current = fundamental_row(metric="shares_outstanding", fiscal_year=2020, value=200, accession="shares-current")
        events, _, _, _ = build_fundamental_events(
            pd.DataFrame([prior, current]), research_start=date(2009, 11, 1),
            research_end=date(2025, 12, 31), minimum_prior_history=0,
        )
        share_event = events.loc[events["feature"].eq("shares_outstanding_growth")].iloc[0]
        self.assertEqual(share_event["feature_quality_flag"], "SPLIT_SENSITIVE_SHARE_COUNT")
        relationships, _ = primary_relationships(panel_rows(10))
        self.assertEqual(len(relationships), 45)
        self.assertIn("shares_outstanding_growth", set(relationships["feature"]))

    def test_information_date_maps_to_strictly_later_close(self):
        event = pd.DataFrame([event_row(0, signal_date="2025-12-01")])
        panel = attach_forward_returns(event, synthetic_prices(), research_end=date(2025, 12, 31))
        self.assertTrue((pd.to_datetime(panel["entry_date"]) > pd.to_datetime(panel["signal_date"])).all())

    def test_late_2025_event_loses_horizons_extending_into_2026(self):
        event = pd.DataFrame([event_row(0, signal_date="2025-12-29")])
        prices = pd.DataFrame({"date": pd.bdate_range("2025-12-01", "2026-02-01"), "Close": np.arange(100, 100 + len(pd.bdate_range("2025-12-01", "2026-02-01")))})
        panel = attach_forward_returns(event, prices, research_end=date(2025, 12, 31))
        self.assertTrue(panel.loc[panel["horizon_days"].isin([3, 5, 10, 20]), "forward_return"].isna().all())
        self.assertFalse(pd.to_datetime(panel["exit_date"], errors="coerce").dt.year.eq(2026).any())

    def test_no_2026_fundamental_information_enters_events(self):
        rows = raw_fcf_history(count=2, start_year=2025)
        events, _, _, _ = build_fundamental_events(pd.DataFrame(rows), research_start=date(2009, 11, 1), research_end=date(2025, 12, 31), minimum_prior_history=0)
        self.assertFalse(pd.to_datetime(events["available_at"], utc=True).dt.year.ge(2026).any())

    def test_two_way_cluster_inference_executes_without_iid_fallback(self):
        relationships, fdr = primary_relationships(panel_rows(), min_n=50, min_unique_tickers=20, min_unique_signal_months=24)
        row = relationships.loc[relationships["feature"].eq("revenue_yoy") & relationships["horizon_days"].eq(5)].iloc[0]
        self.assertEqual(row["covariance_method"], "TWO_WAY_CLUSTER_TICKER_SIGNAL_MONTH")
        self.assertNotIn("IID", row["covariance_method"])
        self.assertEqual(len(fdr), len(FEATURES) * len(HORIZONS))
        self.assertGreater(row["p_value"], 0)
        self.assertTrue(np.isfinite(row["neg_log10_p_value"]))
        self.assertAlmostEqual(row["coefficient_bps"], row["coefficient"] * 10000)

    def test_primary_rows_report_event_day_sign_agreement(self):
        panel = panel_rows()
        relationships, _ = primary_relationships(
            panel, min_n=50, min_unique_tickers=20, min_unique_signal_months=24,
        )
        result = add_event_day_sign_agreement(relationships, event_day_sensitivity(panel))
        row = result.loc[result["feature"].eq("revenue_yoy") & result["horizon_days"].eq(5)].iloc[0]
        self.assertTrue(bool(row["event_day_sign_agreement"]))
        self.assertTrue(np.isfinite(row["event_day_coefficient"]))

    def test_zero_p_value_underflow_is_floored(self):
        panel = panel_rows()
        panel["forward_return"] = 0.002 * panel["research_feature_value"]
        relationships, fdr = primary_relationships(
            panel, min_n=50, min_unique_tickers=20, min_unique_signal_months=24,
        )
        row = relationships.loc[
            relationships["feature"].eq("revenue_yoy") & relationships["horizon_days"].eq(5)
        ].iloc[0]
        fdr_row = fdr.loc[fdr["feature"].eq("revenue_yoy") & fdr["horizon_days"].eq(5)].iloc[0]
        self.assertEqual(row["p_value"], np.finfo(float).tiny)
        self.assertEqual(fdr_row["q_value"], np.finfo(float).tiny)
        self.assertAlmostEqual(row["neg_log10_p_value"], -np.log10(np.finfo(float).tiny))

    def test_feature_value_diagnostics_are_explicitly_diagnostic(self):
        events = pd.DataFrame([event_row(i) for i in range(5)])
        diagnostics = feature_value_diagnostics(events)
        row = diagnostics.loc[diagnostics["feature"].eq("revenue_yoy")].iloc[0]
        self.assertEqual(row["n"], 5)
        self.assertTrue(row["diagnostic_only"])
        self.assertEqual(row["min"], 0)
        self.assertEqual(row["max"], 4)

    def test_low_sample_rules_remain_visible(self):
        relationships, _ = primary_relationships(panel_rows(10), min_n=50, min_unique_tickers=20, min_unique_signal_months=24)
        row = relationships.loc[relationships["feature"].eq("revenue_yoy") & relationships["horizon_days"].eq(5)].iloc[0]
        self.assertEqual(row["sample_status"], "LOW_SAMPLE")
        self.assertFalse(row["reliable_sample"])

    def test_bh_fdr_is_deterministic(self):
        values = [0.01, 0.04, 0.03, np.nan]
        np.testing.assert_allclose(benjamini_hochberg(values), benjamini_hochberg(values), equal_nan=True)
        np.testing.assert_allclose(benjamini_hochberg(values)[:3], [0.03, 0.04, 0.04])

    def test_quintile_duplicate_edges_are_safe(self):
        result = quintile_diagnostics(panel_rows(30, duplicate_values=True), minimum_n=25)
        self.assertEqual(result.iloc[0]["status"], "INSUFFICIENT_VARIATION")

    def test_event_day_sensitivity_is_unweighted_and_not_historical_index(self):
        panel = panel_rows()
        panel["index_weight"] = np.linspace(0.001, 0.1, len(panel))
        result = event_day_sensitivity(panel)
        self.assertTrue(result["weighting"].eq("UNWEIGHTED_EVENT_DAY_MEDIAN").all())
        self.assertFalse(result["historical_index_membership_claim"].any())

    def test_roll_suspect_filtering_produces_three_samples(self):
        result = roll_sensitivity(panel_rows(), horizons=[5])
        self.assertEqual(set(result["sample"]), {"ALL", "EXCLUDE_RETURN_SUSPECTS", "EXCLUDE_RETURN_OR_VOLUME_SUSPECTS"})
        self.assertFalse(result["suspect_dates_are_confirmed_rolls"].any())

    def test_rolling_window_stability_executes(self):
        panel = panel_rows(132)
        windows, summary = rolling_stability(panel, research_start=date(2015, 1, 1), research_end=date(2025, 12, 31), minimum_n=10)
        self.assertFalse(windows.empty)
        self.assertIn("stable_direction", summary.columns)

    def test_historical_ndx_aggregate_remains_blocked(self):
        with self.assertRaisesRegex(ValueError, "DEFERRED_SURVIVORSHIP_RISK"):
            enforce_survivorship_guard(historical_membership_available=False, operation="historical_index_aggregation")

    def test_current_only_alpha_fields_are_excluded(self):
        row = fundamental_row(metric="forward_eps")
        events, _, _, _ = build_fundamental_events(pd.DataFrame([row]), research_start=date(2009, 11, 1), research_end=date(2025, 12, 31), minimum_prior_history=0)
        self.assertTrue(events.empty)

    def test_empty_local_run_makes_no_alpha_call_or_empirical_claim(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            config = yaml.safe_load(DEFAULT_CONFIG.read_text())
            inputs = {}
            for name, relative in config["inputs"].items():
                path = root / Path(relative).name
                inputs[name] = str(path)
            pd.DataFrame(columns=["ticker"]).to_csv(inputs["fundamentals"], index=False)
            pd.DataFrame(columns=["ticker", "source_role"]).to_csv(inputs["current_universe"], index=False)
            Path(inputs["pass1_handoff"]).write_text(json.dumps({"current_universe_source": "PROXY_QQQ_HOLDINGS", "current_universe_status": "PROXY_QQQ_CURRENT"}))
            pd.DataFrame(columns=["ticker"]).to_csv(inputs["current_snapshot"], index=False)
            pd.DataFrame({"date": ["2025-01-02"], "Close": [100]}).to_csv(inputs["prices"], index=False)
            pd.DataFrame(columns=["ticker", "date"]).to_csv(inputs["return_roll_suspects"], index=False)
            pd.DataFrame(columns=["ticker", "date"]).to_csv(inputs["volume_roll_suspects"], index=False)
            config["inputs"] = inputs
            config["outputs"] = {"directory": str(root / "results"), "report": str(root / "report.md")}
            config_path = root / "config.yaml"
            config_path.write_text(yaml.safe_dump(config, sort_keys=False))
            with patch("requests.Session.request", side_effect=AssertionError("network forbidden")):
                result = run_part2_pass2(config_path=config_path, timestamp="2026-10-02T00:00:00Z")
            handoff = result["handoff"]
            self.assertEqual(handoff["status"], "LOCAL_DATA_REQUIRED")
            self.assertFalse(handoff["real_empirical_results_generated"])
            self.assertFalse(handoff["historical_ndx_aggregate_performed"])
            self.assertFalse(handoff["2026_outcomes_included"])
            self.assertFalse(handoff["trading_strategy_generated"])
            self.assertFalse(handoff["directional_recommendation_generated"])
            self.assertFalse(handoff["composite_fundamental_score_generated"])
            self.assertEqual(handoff["alpha_enrichment_status"], "DEFERRED_RATE_LIMITED")

    def test_synthetic_populated_runner_executes_real_analysis_path(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            rows = []
            for ticker_index in range(20):
                ticker = f"T{ticker_index:02d}"
                for quarter_index, period_end in enumerate(pd.date_range("2017-03-31", periods=32, freq="QE")):
                    quarter = quarter_index % 4 + 1
                    fiscal_year = period_end.year
                    period_start = period_end - pd.offsets.Day(89)
                    accepted = period_end + pd.offsets.Day(30 + ticker_index % 5)
                    rows.append(fundamental_row(
                        ticker=ticker, metric="free_cash_flow", fiscal_year=fiscal_year,
                        fiscal_period=f"Q{quarter}", period_start=period_start.date().isoformat(),
                        period_end=period_end.date().isoformat(),
                        value=100 + ticker_index * 3 + quarter_index * 5 + (quarter_index % 3),
                        accepted=accepted.strftime("%Y-%m-%dT20:00:00Z"),
                        filed=accepted.date().isoformat(),
                    ))
            input_paths = {
                "fundamentals": root / "fundamentals.csv",
                "current_universe": root / "universe.csv",
                "pass1_handoff": root / "pass1.json",
                "current_snapshot": root / "snapshot.csv",
                "prices": root / "prices.csv",
                "return_roll_suspects": root / "return_roll.csv",
                "volume_roll_suspects": root / "volume_roll.csv",
            }
            pd.DataFrame(rows).to_csv(input_paths["fundamentals"], index=False)
            pd.DataFrame({"ticker": [f"T{i:02d}" for i in range(20)], "source_role": "PROXY_QQQ_HOLDINGS"}).to_csv(input_paths["current_universe"], index=False)
            input_paths["pass1_handoff"].write_text(json.dumps({"current_universe_source": "PROXY_QQQ_HOLDINGS", "current_universe_status": "PROXY_QQQ_CURRENT"}))
            pd.DataFrame({"ticker": [f"T{i:02d}" for i in range(20)]}).to_csv(input_paths["current_snapshot"], index=False)
            price_dates = pd.bdate_range("2016-01-01", "2025-12-31")
            closes = 10000 + np.arange(len(price_dates)) * 0.7 + np.sin(np.arange(len(price_dates)) / 13) * 50
            pd.DataFrame({"date": price_dates, "Close": closes}).to_csv(input_paths["prices"], index=False)
            pd.DataFrame(columns=["ticker", "date"]).to_csv(input_paths["return_roll_suspects"], index=False)
            pd.DataFrame(columns=["ticker", "date"]).to_csv(input_paths["volume_roll_suspects"], index=False)
            config = yaml.safe_load(DEFAULT_CONFIG.read_text())
            config["inputs"] = {name: str(path) for name, path in input_paths.items()}
            config["outputs"] = {"directory": str(root / "results"), "report": str(root / "report.md")}
            config_path = root / "config.yaml"
            config_path.write_text(yaml.safe_dump(config, sort_keys=False))
            result = run_part2_pass2(config_path=config_path, timestamp="2026-10-02T00:00:00Z")
            handoff = result["handoff"]
            self.assertTrue(handoff["real_empirical_results_generated"])
            self.assertEqual(handoff["primary_test_count"], 45)
            self.assertGreater(handoff["reliable_test_count"], 0)
            self.assertTrue(handoff["ready_for_part3"])
            self.assertFalse(handoff["historical_ndx_aggregate_performed"])
            self.assertFalse(handoff["2026_outcomes_included"])
            self.assertEqual(result["manifest"]["covariance_method"], "TWO_WAY_CLUSTER_TICKER_SIGNAL_MONTH")

    def test_part1_and_frozen_macro_files_are_not_outputs(self):
        config = yaml.safe_load(DEFAULT_CONFIG.read_text())
        output_values = set(config["outputs"].values())
        self.assertFalse(any("part1" in value.lower() or "frozen_monthly" in value for value in output_values))


if __name__ == "__main__":
    unittest.main()
