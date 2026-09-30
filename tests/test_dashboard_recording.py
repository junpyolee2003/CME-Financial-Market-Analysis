from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import pandas as pd

from src.dashboard.common import load_config, read_json, save_json, save_table
from src.dashboard.jobs import record_regime, refresh


class DashboardRecordingTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.config = load_config(mode="operator")
        self.config["cache_root"] = Path(self.temp.name) / "cache"
        self.when = date(2026, 9, 28)

    def fake_sources(self, config, as_of, run_dir, **kwargs):
        return pd.DataFrame({"series_id": ["test"], "status": ["ok"]})

    def fake_vintages(self, config, as_of, run_dir, **kwargs):
        return pd.DataFrame({"series_id": ["test"], "status": ["ok"]})

    def fake_model(self, config, run_dir, as_of, status, vintages):
        save_table(pd.DataFrame({"AsOf_Date": pd.to_datetime(["2026-09-25"]),
                                 "Final_Regime": ["Recovery"]}), run_dir / "regime/history")
        candidate = {"status": "ready", "effective_date": "2026-09-25",
                     "requested_as_of": str(as_of), "run_id": run_dir.name,
                     "latest": {"Final_Regime": "Recovery"}}
        save_json(candidate, run_dir / "regime/summary.json")
        return candidate

    def test_refresh_does_not_record_and_buttons_append_distinct_records(self):
        with patch("src.dashboard.model.prepare_baseline"), \
             patch("src.dashboard.data.refresh_sources", side_effect=self.fake_sources), \
             patch("src.dashboard.data.refresh_vintages", side_effect=self.fake_vintages), \
             patch("src.dashboard.model.run_model", side_effect=self.fake_model):
            result = refresh(self.config, self.when, run_id="test_001")
        self.assertEqual(result, 0)
        cache = self.config["cache_root"]
        run = cache / "runs/test_001"
        self.assertFalse((cache / "last_regime.json").exists())
        self.assertFalse((run / "regime/recorded_signal.csv").exists())
        self.assertFalse((run / "regime/records").exists())
        self.assertEqual(read_json(run / "manifest.json")["regime"]["status"], "ready")
        provisional = record_regime(self.config, "provisional")
        self.assertEqual(provisional["kind"], "provisional")
        self.assertEqual(provisional["status"], "ok")
        self.assertEqual(provisional["requested_as_of"], str(self.when))
        with self.assertRaisesRegex(ValueError, "already has a record"):
            record_regime(self.config, "provisional")
        weekly = record_regime(self.config, "weekly")
        self.assertEqual(weekly["kind"], "weekly")
        self.assertNotEqual(weekly["record_id"], provisional["record_id"])
        self.assertEqual(read_json(cache / "last_regime.json")["record_id"], weekly["record_id"])
        self.assertEqual(read_json(run / "manifest.json")["regime"]["status"], "ready")
        for record in (provisional, weekly):
            path = run / "regime/records" / record["record_id"]
            self.assertTrue((path / "recorded_signal.parquet").exists())
            self.assertEqual(read_json(path / "summary.json")["kind"], record["kind"])

    def test_failed_or_incomplete_refresh_cannot_be_recorded(self):
        cache = self.config["cache_root"]
        run = cache / "runs/failed_001"
        save_json({"run_id": "failed_001"}, cache / "latest.json")
        save_json({"status": "ready"}, run / "regime/summary.json")
        save_json({"run_id": "failed_001", "sources": {"ok": 1, "failed": 1},
                   "vintages": {"ok": 1}}, run / "manifest.json")
        save_table(pd.DataFrame({"AsOf_Date": ["2026-09-25"]}), run / "regime/history")
        with self.assertRaisesRegex(ValueError, "failed/stale"):
            record_regime(self.config, "weekly")
        self.assertFalse((cache / "last_regime.json").exists())

    def test_viewer_cannot_record(self):
        viewer = load_config(mode="viewer", cache_root=Path(self.temp.name) / "viewer")
        with self.assertRaises(PermissionError):
            record_regime(viewer, "weekly")
        self.assertFalse(viewer["cache_root"].exists())


if __name__ == "__main__":
    unittest.main()
