import csv
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "analysis" / "integration" / "part5a"


def rows(name):
    with (OUT / name).open(encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def test_required_branches_and_frozen_head():
    inventory = rows("branch_inventory.csv")
    required = {"main", "NASDAQ100", "feature/dashboard-explicit-regime-recording", "gold", "silver", "analysis/wti-first-pass", "NG-Analysis"}
    assert {r["branch"] for r in inventory} == required
    handoff = json.loads((OUT / "part5a_handoff.json").read_text(encoding="utf-8"))
    assert handoff["frozen_nq_head"] == "8f5758da3ce1002e6e515cb33903948a137a99f2"
    assert handoff["ready_for_part5b"] is True
    assert handoff["part5b_implementation_order"]


def test_workspaces_assets_and_enum_contracts():
    gaps = rows("dashboard_component_gap_map.csv")
    assert {"MACRO_REGIME", "ASSET_ANALYSIS", "EVENT_CALENDAR"} <= {r["dashboard_workspace"] for r in gaps}
    assert {"NQ", "GC", "SI", "CL", "NG"} <= {r["asset"] for r in rows("asset_coverage_matrix.csv")}
    assert all(r["status"] in {"READY", "PARTIAL", "MISSING", "BLOCKED_PROVIDER", "BLOCKED_LICENSE", "MIGRATION_REQUIRED"} for r in gaps)
    components = rows("component_audit.csv")
    assert all(r["reuse_decision"] in {"REUSE", "FIX", "EXTEND", "REPLACE", "REJECT"} for r in components)


def test_options_current_update_and_portability_are_honest():
    options = rows("options_integration_audit.csv")
    assert {r["asset"] for r in options} == {"NQ", "GC", "SI", "CL", "NG"}
    assert all(r["ETF_substitution_allowed"] == "false" for r in options)
    assert all("futures options" in r["required_identity"] for r in options)
    auto = rows("auto_update_audit.csv")
    assert all("AUTO_UPDATE_CAPABLE" in r for r in auto)
    assert any(r["manual_dependency"] == "true" for r in auto)
    assert next(r for r in auto if r["component_id"] == "release_zip_viewer")["audit_status"] == "MIGRATION_REQUIRED"
    assert next(r for r in auto if r["component_id"] == "macro_terminal_mock_market")["audit_status"] == "MIGRATION_REQUIRED"
    portability = rows("team_portability_audit.csv")
    assert all("TEAM_PORTABLE" in r for r in portability)
    assert any(r["absolute_path_dependency"] == "true" for r in portability)


def test_real_news_mock_market_and_no_secret_values():
    components = {r["component_id"]: r for r in rows("component_audit.csv")}
    assert components["telegram_real_news"]["provider"] == "Telegram MTProto"
    assert components["macro_terminal_mock_market"]["production_readiness"] == "REJECTED"
    forbidden = ["TELEGRAM_API_HASH=", "FRED_API_KEY=", "EIA_API_KEY=", "TERMINAL_PASSWORD="]
    for path in OUT.iterdir():
        if path.is_file():
            text = path.read_text(encoding="utf-8")
            assert not any(token in text for token in forbidden)


def test_frozen_nq_files_not_modified_by_package():
    # Part 5A may add integration artifacts only; the manifest must not claim frozen NQ outputs.
    manifest = json.loads((OUT / "part5a_manifest.json").read_text(encoding="utf-8"))
    assert all(not item["path"].startswith("analysis/nq/") for item in manifest["outputs"])
    frozen_paths = ["analysis/nq", "src/nq", "config/nq_backtest_v1.yaml", "config/nq_events_v1.yaml",
                    "config/nq_features_v1.yaml", "config/nq_live_sources_v1.yaml", "config/nq_part1_v1.yaml",
                    "config/nq_part2_pass2_v1.yaml", "config/nq_part2_v1.yaml", "config/nq_part3_pass2_v1.yaml",
                    "config/nq_part3_v1.yaml", "config/nq_part4_pass2_v1.yaml", "config/nq_part4_v1.yaml",
                    "config/nq_research_v1.yaml", "config/nq_sources_v1.yaml", "config/nq_strategy_v1.yaml"]
    changed = subprocess.run(
        ["git", "diff", "--name-only", "8f5758da3ce1002e6e515cb33903948a137a99f2", "--", *frozen_paths],
        cwd=ROOT, check=True, capture_output=True, text=True,
    ).stdout.strip()
    assert changed == ""
