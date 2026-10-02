"""Orchestration for NQ Part 4 Pass 1 technical/options infrastructure."""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
from typing import Any

import pandas as pd
import yaml

from src.nq.options import build_nq_options_state, options_feature_catalog
from src.nq.providers.base import atomic_csv, atomic_json
from src.nq.technical import build_nq_technical_state, technical_feature_catalog


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = ROOT / "config/nq_part4_v1.yaml"
FROZEN_PATHS = (
    "analysis/nq/results/part1", "analysis/nq/results/part2", "analysis/nq/results/part3",
    "analysis/nq/research/PART1_MACRO_NQ_RESEARCH.md",
    "analysis/nq/research/PART2_FUNDAMENTAL_NQ_RESEARCH.md",
    "analysis/nq/research/PART3_MARKET_DRIVER_NQ_RESEARCH.md",
    "config/nq_part1_v1.yaml", "config/nq_part2_v1.yaml", "config/nq_part3_v1.yaml",
    "config/nq_part3_pass2_v1.yaml",
)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def load_config(path: Path = DEFAULT_CONFIG) -> dict[str, Any]:
    config = yaml.safe_load(path.read_text(encoding="utf-8"))
    if config.get("part") != 4 or config.get("pass") != 1:
        raise ValueError("NQ Part 4 Pass 1 config required")
    if any(bool(value) for value in config["scope"].values()):
        raise ValueError("Part 4 Pass 1 prohibited scope is enabled")
    return config


def assert_frozen_upstream(config: dict[str, Any]) -> None:
    required = str(config["required_head"])
    current = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, check=True, capture_output=True, text=True).stdout.strip()
    if current != required:
        raise RuntimeError(f"Part 4 Pass 1 must start from required head {required}; found {current}")
    result = subprocess.run(["git", "diff", "--quiet", required, "--", *FROZEN_PATHS], cwd=ROOT)
    if result.returncode != 0:
        raise RuntimeError("frozen Part 1-3 files have changed")


def _write_report(path: Path, handoff: dict[str, Any], technical_snapshot: pd.DataFrame) -> None:
    daily = technical_snapshot.loc[technical_snapshot["timeframe"].eq("DAILY")].iloc[0]
    weekly = technical_snapshot.loc[technical_snapshot["timeframe"].eq("WEEKLY")].iloc[0]
    text = "\n".join([
        "# NQ Part 4 Pass 1 — Technical and Futures-Options Audit", "",
        "## Scope", "",
        "This pass implements descriptive common engines and an NQ reference state. It performs no predictive research, creates no score, scenario, directional recommendation, or trade plan, and does not use 2026 forward outcomes.", "",
        "## Common technical engine", "",
        f"Daily and weekly engines completed from Yahoo NQ=F continuous auxiliary bars. Current descriptive states are `{daily['trend_state']}` daily and `{weekly['trend_state']}` weekly. Continuous-series levels are explicitly not actual-contract execution levels.", "",
        "Centered swing geometry is unavailable until `confirmation_date`; support/resistance, H&S candidates, Fibonacci anchors, and trendlines use only confirmed pivots. Thresholds are preregistered in `config/technical_engine_v1.yaml` and were not tuned on forward returns.", "",
        "## Common futures-options engine", "",
        "The provider-neutral raw-chain schema retains observed timestamps, source roles, delays, freshness, entitlement, quality flags, and nullable IV/OI/Greeks. Derived features are `CANDIDATE_UNVALIDATED`. Dealer GEX, gamma flip, dealer positioning, and max-pain measures are assumption-dependent and excluded by default.", "",
        f"NQ current chain status is `{handoff['nq_options_current_snapshot_status']}`. CQG is `{handoff['cqg_options_status']}`, licensed CME is `{handoff['cme_options_status']}`, and Yahoo futures options are `{handoff['yahoo_options_status']}`. No chain, IV, OI, volume, or Greeks were fabricated.", "",
        "## Multi-asset and archive readiness", "",
        "NQ, GC, SI, CL, and NG futures-options targets are registered without substituting QQQ/NDX, GLD, SLV, USO, or UNG options. Timestamped raw-chain storage is reserved under the gitignored `data/update_cache/options/<ASSET>/` convention.", "",
        "## Handoff", "",
        f"Ready for Part 4 Pass 2: `{str(handoff['ready_for_part4_pass2']).lower()}`. Ready for Part 5 integration: `{str(handoff['ready_for_part5_integration']).lower()}`. Options research remains conditional on legally accessible, PIT-defensible history.", "",
    ])
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def run_part4_pass1(config_path: Path = DEFAULT_CONFIG, *, refresh_current: bool = False) -> dict[str, Any]:
    config = load_config(config_path)
    assert_frozen_upstream(config)
    output_dir = ROOT / config["outputs"]["directory"]
    output_dir.mkdir(parents=True, exist_ok=True)

    technical = build_nq_technical_state(config)
    options = build_nq_options_state(config, refresh_current=refresh_current)
    technical_catalog = technical_feature_catalog()
    options_catalog = options_feature_catalog()

    frames = {
        "technical_feature_catalog.csv": technical_catalog,
        "technical_current_snapshot.csv": technical["snapshot"],
        "price_structure_snapshot.csv": technical["structures"],
        "candlestick_snapshot.csv": technical["candles"],
        "chart_pattern_snapshot.csv": technical["charts"],
        "options_feature_catalog.csv": options_catalog,
        "options_history_availability.csv": options["history"],
        "options_current_snapshot.csv": options["snapshot"],
        "options_strike_concentration.csv": options["strike_concentration"],
        "options_expiry_summary.csv": options["expiry_summary"],
        "multi_asset_options_registry.csv": options["registry"],
    }
    for filename, frame in frames.items():
        atomic_csv(frame, output_dir / filename)
    atomic_json(options["provider_status"], output_dir / "options_provider_status.json")

    snapshot = options["snapshot"].iloc[0]
    history = dict(zip(options["history"]["asset"], options["history"]["status"]))
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    handoff = {
        "part": 4, "pass": 1, "status": "COMPLETE", "as_of": now,
        "technical_engine_status": "COMPLETE",
        "technical_daily_status": "COMPLETE",
        "technical_weekly_status": "COMPLETE",
        "incremental_update_ready": True,
        "technical_candidate_feature_count": int(len(technical_catalog)),
        "candlestick_engine_status": "COMPLETE_DETERMINISTIC",
        "head_shoulders_engine_status": "COMPLETE_CONSERVATIVE_CANDIDATE_LOGIC",
        "fibonacci_engine_status": "COMPLETE_OBJECTIVE_CONFIRMED_ANCHORS",
        "trendline_engine_status": "COMPLETE_CONFIRMED_ANCHORS",
        "technical_input_quality_audit": technical["input_quality_audit"],
        "options_engine_status": "COMPLETE_PROVIDER_NEUTRAL_INTERFACE",
        "options_target_assets": ["NQ", "GC", "SI", "CL", "NG"],
        "options_multi_asset_registry_ready": True,
        "nq_options_provider_status": options["provider_status"]["overall_status"],
        "cqg_options_status": options["provider_status"]["providers"]["CQG"]["status"],
        "cme_options_status": options["provider_status"]["providers"]["CME_LICENSED"]["status"],
        "yahoo_options_status": options["provider_status"]["providers"]["YAHOO"]["status"],
        "nq_options_current_snapshot_status": snapshot["status"],
        "nq_options_chain_available": bool(snapshot["chain_obtained"]),
        "nq_options_iv_available": bool(snapshot["iv_available"]),
        "nq_options_oi_available": bool(snapshot["oi_available"]),
        "nq_options_volume_available": bool(snapshot["volume_available"]),
        "nq_options_greeks_available": bool(snapshot["greeks_available"]),
        "options_history_status_by_asset": history,
        "options_candidate_feature_count": int(len(options_catalog)),
        "options_archive_ready": True,
        "options_archive_root": "data/update_cache/options/<ASSET>/",
        "technical_options_interface_ready": True,
        "2026_outcomes_used_for_inference": False,
        "predictive_research_performed": False,
        "technical_score_generated": False,
        "options_score_generated": False,
        "scenario_generated": False,
        "directional_recommendation_generated": False,
        "trade_plan_generated": False,
        "ready_for_part4_pass2": True,
        "ready_for_part5_integration": True,
        "local_rerun_required": False,
        "exact_local_command": "python scripts/run_nq_part4_pass1.py",
        "optional_current_refresh_command": "python scripts/run_nq_part4_pass1.py --refresh-current",
    }
    atomic_json(handoff, output_dir / "part4_pass1_handoff.json")
    report_path = ROOT / config["outputs"]["report"]
    _write_report(report_path, handoff, technical["snapshot"])

    input_paths = [
        ROOT / "config/technical_engine_v1.yaml", ROOT / "config/options_engine_v1.yaml", config_path,
        ROOT / config["nq_price"]["path"], ROOT / "analysis/nq/results/part3/pass2/part3_pass2_handoff.json",
    ]
    outputs = [path for path in output_dir.iterdir() if path.is_file() and path.name != "part4_pass1_manifest.json"] + [report_path]
    manifest = {
        "part": 4, "pass": 1, "run_timestamp": now, "branch": "NASDAQ100",
        "required_head": config["required_head"],
        "git_commit_at_run": subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, check=True, capture_output=True, text=True).stdout.strip(),
        "refresh_current_requested": bool(refresh_current),
        "input_hashes": {str(path.relative_to(ROOT)): _sha256(path) for path in input_paths},
        "output_hashes": {str(path.relative_to(ROOT)): _sha256(path) for path in sorted(outputs)},
        "raw_chain_committed": False,
        "secrets_emitted": False,
        "predictive_research_performed": False,
    }
    atomic_json(manifest, output_dir / "part4_pass1_manifest.json")
    return {"handoff": handoff, "technical": technical, "options": options, "manifest": manifest}
