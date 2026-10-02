from datetime import date
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

import pandas as pd
import yaml

from src.nq.events import make_event_id
from src.nq.live import FAST_MARKET_COLUMNS, normalize_fast_market_record
from src.nq.market_drivers import (
    DEFAULT_CONFIG,
    REQUIRED_BASE,
    ProviderSchemaError,
    _series_audit,
    build_breadth_status,
    build_cross_asset_catalog,
    build_event_coverage,
    build_positioning_snapshot,
    cftc_information_dates,
    load_config,
    next_eligible_signal_date,
    normalize_official_release,
    parse_bls_release_payload,
    parse_census_release_payload,
    run_part3_pass1,
)


ROOT = Path(__file__).resolve().parents[1]


class NQPart3Pass1Tests(unittest.TestCase):
    def test_frozen_macro_part1_and_part2_remain_unchanged(self):
        protected = [
            "config/regime_baseline_v2.yaml",
            "config/regime_operations_v1.yaml",
            "analysis/snapshots/frozen_monthly_regimes_2009_2025.csv",
            "analysis/nq/results/part1",
            "analysis/nq/results/part2",
        ]
        result = subprocess.run(
            ["git", "diff", "--quiet", REQUIRED_BASE, "--", *protected], cwd=ROOT, check=False,
        )
        self.assertEqual(result.returncode, 0)

    def test_completed_market_observation_is_never_same_close(self):
        eligible = pd.to_datetime(["2026-10-02", "2026-10-05", "2026-10-06"])
        signal = next_eligible_signal_date("2026-10-02", eligible)
        self.assertEqual(signal, pd.Timestamp("2026-10-05"))
        self.assertGreater(signal, pd.Timestamp("2026-10-02"))

    def test_cftc_availability_uses_release_date_not_as_of_date(self):
        available, signal = cftc_information_dates(
            {"as_of_date": "2026-09-15", "release_date": "2026-09-18"}
        )
        self.assertEqual(available, pd.Timestamp("2026-09-18"))
        self.assertEqual(signal, pd.Timestamp("2026-09-21"))
        self.assertNotEqual(available, pd.Timestamp("2026-09-15"))

    def test_weekly_liquidity_is_not_silently_pit_safe(self):
        config = load_config()
        audit, _ = _series_audit(config, date(2026, 10, 2))
        rows = audit.loc[audit["series_id"].isin(["WALCL", "WTREGEN", "WRBWFRBL"])]
        self.assertTrue(rows["point_in_time_status"].eq("PIT_UNCLEAR").all())
        self.assertFalse(rows["historical_research_allowed"].any())
        self.assertTrue(rows["available_at"].eq("").all())

    def test_historical_breadth_block_and_current_proxy_separation(self):
        breadth = build_breadth_status().set_index("dataset")
        historical = breadth.loc["historical_ndx_breadth"]
        current = breadth.loc["current_proxy_breadth"]
        self.assertEqual(historical["status"], "DEFERRED_SURVIVORSHIP_RISK")
        self.assertFalse(historical["historical_research_allowed"])
        self.assertEqual(current["cohort_definition"], "CURRENT_PROXY_BREADTH")
        self.assertFalse(current["historical_research_allowed"])
        self.assertTrue(current["current_dashboard_allowed"])

    def test_required_metals_and_energy_are_cross_asset_inputs(self):
        catalog, _, _ = build_cross_asset_catalog(load_config(), date(2026, 10, 2))
        self.assertTrue({"GC", "SI", "HG", "CL", "NG"}.issubset(set(catalog["asset"])))

    def test_yahoo_futures_are_auxiliary_only(self):
        catalog, _, _ = build_cross_asset_catalog(load_config(), date(2026, 10, 2))
        self.assertTrue(catalog["source_role"].eq("AUXILIARY").all())
        self.assertFalse(catalog["exact_futures_pnl_allowed"].any())
        self.assertFalse(catalog["official_realtime_claim"].any())

    def test_live_schema_and_realtime_evidence_guard(self):
        self.assertIn("event_time", FAST_MARKET_COLUMNS)
        self.assertIn("received_at", FAST_MARKET_COLUMNS)
        record = normalize_fast_market_record(
            asset="NQ", symbol="NQ=F", contract="CONTINUOUS_AUXILIARY",
            event_time="2026-10-02T12:00:00Z", received_at="2026-10-02T12:00:03Z",
            price=25000, provider="test", source_role="AUXILIARY", source_tier="Tier 4",
            entitlement_status="REALTIME_ENTITLED", declared_delay_seconds=None,
            stale_after_seconds=30, entitlement_verified=False,
        )
        self.assertFalse(record["is_realtime"])
        self.assertEqual(record["entitlement_status"], "UNKNOWN")

    def test_consensus_and_surprise_remain_null_without_approved_provider(self):
        _, metric = normalize_official_release(
            event_category="INFLATION", event_type="CPI",
            scheduled_at="2026-10-13T08:30:00-04:00", provider="BLS",
            source_identifier="BLS:CPI:2026-09", collected_at="2026-10-13T12:31:00Z",
            metric_name="headline_cpi", unit="index", actual=310.0, prior=309.0,
            consensus=309.5, consensus_approved=False,
        )
        self.assertIsNone(metric["consensus"])
        self.assertIsNone(metric["raw_surprise"])
        self.assertIsNone(metric["surprise_pct"])

    def test_earnings_events_are_preserved_and_ids_deterministic(self):
        before = (ROOT / "data/processed/nq/events/events.csv").read_bytes()
        coverage = build_event_coverage(load_config())
        earnings = coverage.loc[coverage["event_type"].eq("EARNINGS_RELEASE")].iloc[0]
        self.assertGreater(earnings["event_count"], 0)
        first = make_event_id(category="EARNINGS", event_type="EARNINGS_RELEASE", symbol="AAPL", reference_period="2026Q3", fiscal_period="Q3", source_identifier="AAPL:2026Q3")
        second = make_event_id(category="EARNINGS", event_type="EARNINGS_RELEASE", symbol="AAPL", reference_period="2026Q3", fiscal_period="Q3", source_identifier="AAPL:2026Q3")
        self.assertEqual(first, second)
        self.assertEqual(before, (ROOT / "data/processed/nq/events/events.csv").read_bytes())

    def test_bls_and_census_parsers_accept_supported_and_reject_unknown_schema(self):
        bls = parse_bls_release_payload({
            "status": "REQUEST_SUCCEEDED", "Results": {"series": [{
                "seriesID": "CUUR0000SA0", "data": [{"year": "2026", "period": "M09", "value": "310.1"}],
            }]},
        })
        self.assertEqual(bls.iloc[0]["series_id"], "CUUR0000SA0")
        census = parse_census_release_payload(
            [["time", "cell_value", "us"], ["2026-09", "100", "1"]],
            required_columns=["time", "cell_value"],
        )
        self.assertEqual(len(census), 1)
        with self.assertRaises(ProviderSchemaError):
            parse_bls_release_payload({"status": "REQUEST_SUCCEEDED", "Results": {}})
        with self.assertRaises(ProviderSchemaError):
            parse_census_release_payload([["unexpected"], ["value"]], required_columns=["time"])

    def test_positioning_snapshot_is_release_aware_and_taxonomies_separate(self):
        result = build_positioning_snapshot(load_config(), date(2026, 10, 2))
        self.assertEqual(set(result["report_type"]), {"TFF", "LEGACY"})
        self.assertTrue((pd.to_datetime(result["available_at"]) == pd.to_datetime(result["release_date"])).all())
        self.assertTrue((pd.to_datetime(result["research_signal_date"]) > pd.to_datetime(result["release_date"])).all())

    def test_runner_emits_governed_compact_outputs_without_predictions(self):
        with tempfile.TemporaryDirectory() as temporary:
            temp = Path(temporary)
            config = yaml.safe_load(DEFAULT_CONFIG.read_text())
            config["paths"]["output_directory"] = str(temp / "results")
            config["paths"]["report"] = str(temp / "report.md")
            path = temp / "config.yaml"
            path.write_text(yaml.safe_dump(config, sort_keys=False))
            result = run_part3_pass1(
                config_path=path, as_of=date(2026, 10, 2), timestamp="2026-10-02T00:00:00Z",
            )
            handoff = result["handoff"]
            self.assertFalse(handoff["predictive_research_performed"])
            self.assertFalse(handoff["scenario_generated"])
            self.assertFalse(handoff["directional_recommendation_generated"])
            self.assertFalse(handoff["trade_plan_generated"])
            self.assertFalse(handoff["composite_market_driver_score_generated"])
            self.assertTrue(handoff["ready_for_part3_pass2"])
            outputs = list((temp / "results").iterdir()) + [temp / "report.md"]
            self.assertTrue(all(file.stat().st_size < 50 * 1024 * 1024 for file in outputs))
            self.assertFalse(any("historical_panel" in file.name for file in outputs))
            live = json.loads((temp / "results/part3_live_provider_status.json").read_text())
            self.assertFalse(live["manual_refresh_required_for_final_design"])


if __name__ == "__main__":
    unittest.main()
