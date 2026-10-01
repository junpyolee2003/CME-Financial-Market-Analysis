"""Build Gold v1 from local files; writes only analysis/results/gold/."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import platform
import sys

import numpy as np
import pandas as pd
import statsmodels
import yaml

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.analysis.gold_macro import (
    CELLS, distribution_summary, factor_observations, normalize_series,
    prepare_panel, regime_observations, regression_summary,
)


def main() -> None:
    config_path = ROOT / "config/gold_macro_v1.yaml"
    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    paths = {key: ROOT / value for key, value in config["paths"].items()}
    tables = {key: pd.read_csv(path) for key, path in paths.items() if key != "output"}
    start, end, cutoff = (config["sample"][key] for key in ("anchor_start", "anchor_end", "price_cutoff"))
    horizons = config["horizons_trading_days"]
    threshold = config["low_sample_warning_below"]
    audit = []
    for key, column in (("gold", "Close"), ("real_yield", "value"), ("dollar", "Close")):
        frame = tables[key]
        values = normalize_series(frame, column, key)
        audit.append({"input": key, "rows": len(frame), "missing_values": int(values.isna().sum()),
                      "nonpositive_values": int((values <= 0).sum()) if key != "real_yield" else None,
                      "date_min": values.index.min(), "date_max": values.index.max()})
        tables[key] = frame.loc[pd.to_datetime(frame.date) <= pd.Timestamp(cutoff)].copy()
    regimes = tables["regimes"].copy()
    regimes["date"] = pd.to_datetime(regimes.date)
    if regimes.date.duplicated().any() or len(regimes) != 194:
        raise ValueError("Expected 194 unique frozen monthly regime dates")
    regimes = regimes.loc[regimes.date.between(start, end)]
    flags = {}
    for key in ("return_flags", "volume_flags"):
        flags[key] = set(pd.to_datetime(tables[key].loc[tables[key].ticker == "GC=F", "date"]))
    panel = prepare_panel(tables["gold"], tables["real_yield"], tables["dollar"])
    reg_obs = regime_observations(regimes, tables["gold"], horizons, flags["return_flags"], flags["volume_flags"])
    expected = len(regimes) * len(horizons)
    if len(reg_obs) != expected:
        raise ValueError(f"Missing exact regime entries or future endpoints: expected {expected}, got {len(reg_obs)}")
    factor_obs, conditional_obs = factor_observations(
        panel, horizons, start, end, flags["return_flags"], flags["volume_flags"],
        lag=config["conditional_2x2"]["factor_lag_gold_sessions"],
    )
    coverage = []
    for name, frame in (("regime", reg_obs), ("regression", factor_obs), ("conditional_2x2", conditional_obs)):
        for h, part in frame.groupby("horizon_days"):
            valid = part.valid if "valid" in part else part.forward_return.notna()
            coverage.append({"analysis": name, "horizon_days": h, "n_candidates": len(part),
                             "n_complete": int(valid.sum()), "n_missing_or_invalid": int((~valid).sum()),
                             "n_zero_condition": int((part.condition == "zero_change").sum()) if "condition" in part else 0,
                             "n_return_roll_windows": int(part.return_roll_suspect.sum()),
                             "n_volume_roll_windows": int(part.volume_roll_suspect.sum()),
                             "anchor_min": part.signal_date.min(), "anchor_max": part.signal_date.max()})
    outputs = {
        "regime_observations": reg_obs,
        "regime_summary": distribution_summary(reg_obs, "regime", sorted(regimes.regime.unique()), threshold),
        "factor_observations": factor_obs,
        "factor_regression": regression_summary(factor_obs, threshold),
        "conditional_observations": conditional_obs,
        "conditional_summary": distribution_summary(conditional_obs, "condition", list(CELLS), threshold, conditional=True),
        "input_audit": pd.DataFrame(audit),
        "coverage": pd.DataFrame(coverage),
    }
    # All calculations/validations precede writing. Never invoke existing builders.
    output_dir = paths["output"]
    if output_dir.resolve() != (ROOT / "analysis/results/gold").resolve():
        raise ValueError("Gold v1 output must stay in analysis/results/gold")
    output_dir.mkdir(parents=True, exist_ok=True)
    for name, frame in outputs.items():
        frame.to_csv(output_dir / f"{name}.csv", index=False, encoding="utf-8-sig", float_format="%.12g")
    hashed = [config_path, *[p for key, p in paths.items() if key != "output"],
              ROOT / "src/analysis/gold_macro.py", ROOT / "src/analysis/conditional_returns.py", Path(__file__)]
    manifest = {"analysis_id": config["analysis_id"], "interpretation": config["interpretation"],
                "config": config, "versions": {"python": platform.python_version(), "pandas": pd.__version__,
                                                "numpy": np.__version__, "statsmodels": statsmodels.__version__},
                "sha256": {p.relative_to(ROOT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in hashed},
                "output_rows": {name: len(frame) for name, frame in outputs.items()}}
    (output_dir / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Gold v1 saved to {output_dir}")
    print(outputs["coverage"].to_string(index=False))


if __name__ == "__main__":
    main()
