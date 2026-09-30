from datetime import date
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile, ZIP_DEFLATED

import pandas as pd

from src.dashboard.common import ROOT, load_config, save_json, save_table, read_table, read_json
from src.dashboard.data import load_secrets
from src.dashboard.jobs import start_refresh, refresh, record_regime
from src.dashboard.sharing import export_snapshot, import_snapshot


class DashboardSharingTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.config = load_config(mode="operator")
        self.config["cache_root"] = self.root / "operator"
        self.config["env_files"] = []
        self.run_id = "test_001"
        self.run = self.config["cache_root"] / "runs" / self.run_id
        frame = pd.DataFrame({"date": pd.to_datetime(["2026-09-24", "2026-09-25"]), "value": [100.0, 101.0]})
        rows = []
        for key, item in self.config["sources"].items():
            values = frame.copy()
            if key == "MOVE":
                values["value"] = 987654321.0
            save_table(values, self.run / "series" / key)
            save_json({"symbol": item["symbol"], "units": "test",
                       "source_url": "https://example.com/prices?api_token=must_not_share"},
                      self.run / "metadata" / f"{key}.json")
            rows.append({"series_id": key, "provider": item["provider"], "status": "ok", "as_of": "2026-09-28"})
        save_table(pd.DataFrame(rows), self.run / "status")
        save_table(pd.DataFrame({"series_id": ["CPIAUCNS"], "status": ["ok"], "message": [""]}), self.run / "vintage_status")
        save_table(pd.DataFrame({"series_id": ["CPIAUCNS"], "date": ["2026-08-01"], "first_release_date": ["2026-09-11"]}), self.run / "release_calendar")
        history = pd.DataFrame({"AsOf_Date": pd.to_datetime(["2026-09-25"]),
                                "Final_Regime": ["High_Inflation_Slowdown"],
                                "KMeans_Macro_Regime": ["High_Inflation_Slowdown"],
                                "Economic_Engine_Regime": ["High_Inflation_Slowdown"],
                                "Risk_Overlay": ["Mixed_Neutral"], "Final_Confidence": [0.2]})
        for name in ("history", "recorded_signal"):
            save_table(history, self.run / "regime" / name)
        save_table(pd.DataFrame({"AsOf_Date": pd.to_datetime(["2026-09-25"]), "Growth_State": [0.1],
                                 "MOVE_Level": [987654321.0]}), self.run / "regime/macro")
        save_table(pd.DataFrame({
            "as_of": pd.to_datetime(["2026-09-25"] * 2), "Series": ["Nasdaq100_Futures", "MOVE"],
            "Reference_Date": pd.to_datetime(["2026-09-25"] * 2),
            "Available_Date_Final": pd.to_datetime(["2026-09-25"] * 2),
            "Value": [101.0, 987654321.0], "Source": ["yfinance", "eodhd"], "method": ["EOD"] * 2
        }), self.run / "regime/input_audit")
        self.summary = {"status": "ok", "effective_date": "2026-09-25",
                        "requested_as_of": "2026-09-28", "recorded_at": "2026-09-28T08:00:00+00:00",
                        "kind": "provisional", "run_id": self.run_id,
                        "latest": history.iloc[-1].drop("AsOf_Date").to_dict()}
        save_json(self.summary, self.run / "regime/summary.json")
        save_json({"run_id": self.run_id, "as_of": "2026-09-28", "collected_at": "2026-09-28T08:00:00+00:00",
                   "elapsed_seconds": 1.0, "kind": "provisional", "runtime": {}, "vintages": {"ok": 1},
                   "regime": self.summary}, self.run / "manifest.json")
        for name in ("latest.json", "last_regime.json"):
            save_json({"run_id": self.run_id}, self.config["cache_root"] / name)

    def export(self):
        return export_snapshot(self.config, output=self.root / "shared.zip")

    def test_export_requires_explicit_record_for_new_refresh(self):
        candidate = {k: v for k, v in self.summary.items() if k not in {"kind", "recorded_at"}}
        candidate["status"] = "ready"
        save_json(candidate, self.run / "regime/summary.json")
        manifest = read_json(self.run / "manifest.json")
        manifest["regime"] = candidate
        manifest.pop("kind")
        manifest["sources"] = {"ok": len(self.config["sources"])}
        save_json(manifest, self.run / "manifest.json")
        with self.assertRaisesRegex(ValueError, "explicit regime record"):
            self.export()
        self.assertFalse((self.root / "shared.zip").exists())
        record = record_regime(self.config, "weekly")
        bundle = self.export()
        imported = import_snapshot(bundle, target=self.root / "viewer")
        self.assertEqual(imported["run_id"], self.run_id)
        self.assertEqual(read_json(self.root / "viewer/runs" / self.run_id / "regime/summary.json")["kind"], "weekly")
        self.assertEqual(read_json(self.run / "regime/summary.json")["status"], "ready")
        self.assertEqual(read_json(self.run / "regime/records" / record["record_id"] / "summary.json")["status"], "ok")

    def test_roundtrip_excludes_move_and_request_tokens(self):
        bundle = self.export()
        target = self.root / "viewer"
        share = import_snapshot(bundle, target=target)
        self.assertEqual(share["source_count"], 46)
        self.assertEqual(share["ratio_count"], 3)
        cfg = load_config(mode="viewer", cache_root=target)
        self.assertNotIn("MOVE", cfg["sources"])
        self.assertEqual(cfg["env_files"], [])
        self.assertFalse((target / "runs" / self.run_id / "series/MOVE.csv").exists())
        audit = read_table(target / "runs" / self.run_id / "regime/input_audit")
        self.assertNotIn("MOVE", set(audit.Series))
        with ZipFile(bundle) as z:
            self.assertFalse(any("daily." in name or "raw/" in name or ".joblib" in name or ".env" in name for name in z.namelist()))
            combined = b"\n".join(z.read(name) for name in z.namelist() if name.endswith((".csv", ".json")))
            self.assertNotIn(b"987654321", combined)
            self.assertNotIn(b"must_not_share", combined)
        self.assertEqual(import_snapshot(bundle, target=target)["run_id"], self.run_id)

    def test_known_secret_rejects_export_without_output(self):
        secret = "test_credential_ABC123456789012"
        env = self.root / ".env"
        env.write_text("EODHD_API_KEY=" + secret)
        self.config["env_files"] = [str(env)]
        save_json({"notes": secret}, self.run / "metadata/NQ.json")
        with self.assertRaisesRegex(ValueError, "credential detected"):
            self.export()
        self.assertFalse((self.root / "shared.zip").exists())

    def test_viewer_entrypoints_block_before_key_reads_or_processes(self):
        cfg = load_config(mode="viewer", cache_root=self.root / "viewer")
        with patch("src.dashboard.data.load_env_file", side_effect=AssertionError("key read")):
            with self.assertRaises(PermissionError):
                load_secrets(cfg)
            with self.assertRaises(PermissionError):
                start_refresh(cfg, date(2026, 9, 28))
            with self.assertRaises(PermissionError):
                refresh(cfg, date(2026, 9, 28))
        self.assertFalse(cfg["cache_root"].exists())

    def rewrite_zip(self, change):
        source = self.export()
        destination = self.root / "bad.zip"
        with ZipFile(source) as z, ZipFile(destination, "w", ZIP_DEFLATED) as out:
            for name in z.namelist():
                out.writestr(name, change(name, z.read(name)))
        return destination

    def test_checksum_tamper_rejected(self):
        bad = self.rewrite_zip(lambda name, data: data + b"changed" if name == "README.txt" else data)
        with self.assertRaisesRegex(ValueError, "checksum mismatch"):
            import_snapshot(bad, target=self.root / "viewer")
        self.assertFalse((self.root / "viewer/latest.json").exists())

    def test_zip_traversal_rejected_before_extraction(self):
        bundle = self.export()
        with ZipFile(bundle, "a") as z:
            z.writestr("../escape.txt", "bad")
        with self.assertRaisesRegex(ValueError, "unsafe ZIP path"):
            import_snapshot(bundle, target=self.root / "viewer")
        self.assertFalse((self.root / "escape.txt").exists())

    def test_existing_run_is_not_overwritten(self):
        bundle = self.export()
        target = self.root / "viewer"
        import_snapshot(bundle, target=target)
        existing = target / "runs" / self.run_id / "series/NQ.csv"
        existing.write_bytes(b"local change")
        with self.assertRaisesRegex(ValueError, "existing snapshot run differs"):
            import_snapshot(bundle, target=target)
        self.assertEqual(existing.read_bytes(), b"local change")

    def test_operator_cache_cannot_be_import_destination(self):
        bundle = self.export()
        with self.assertRaisesRegex(ValueError, "운영자"):
            import_snapshot(bundle, target=ROOT / "data/update_cache/dashboard")

    def test_viewer_pages_and_disabled_refresh_without_keys(self):
        from streamlit.testing.v1 import AppTest
        bundle = self.export()
        target = self.root / "viewer"
        import_snapshot(bundle, target=target)
        with patch.dict(os.environ, {"CME_DASHBOARD_MODE": "viewer", "CME_DASHBOARD_VIEWER_CACHE": str(target),
                                     "FRED_API_KEY": "", "EODHD_API_KEY": ""}), \
             patch("src.dashboard.data.load_env_file", side_effect=AssertionError("viewer must not read keys")), \
             patch("src.operations.market_inputs._request_bytes", side_effect=AssertionError("viewer must not request data")):
            app = AppTest.from_file(str(ROOT / "dashboard/app.py"), default_timeout=30).run()
            self.assertFalse(app.exception, [e.message for e in app.exception])
            self.assertTrue(next(b for b in app.sidebar.button if b.label == "데이터 갱신").disabled)
            self.assertFalse(any(b.label in {"이벤트·임시 기록", "주간 공식 기록"} for b in app.sidebar.button))
            for page in ["변동성", "매크로", "레짐", "데이터 상태", "종합"]:
                app.sidebar.radio[0].set_value(page).run()
                self.assertFalse(app.exception, [e.message for e in app.exception])
            for widget in app.selectbox:
                if widget.label == "상세 지표 선택":
                    self.assertNotIn("MOVE", widget.options)


if __name__ == "__main__":
    unittest.main()
