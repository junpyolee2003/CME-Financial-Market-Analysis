"""Validate the frozen live-forecast preregistration and append-only log schema."""

from __future__ import annotations

import csv
from pathlib import Path

import yaml


PROJECT_ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = PROJECT_ROOT / "config" / "preregistration_v1.yaml"
LOG_PATH = PROJECT_ROOT / "analysis" / "preregistration" / "live_forecasts.csv"

REQUIRED_LOG_COLUMNS = (
    "record_id",
    "parent_record_id",
    "created_at_et",
    "available_data_cutoff_et",
    "signal_type",
    "asset",
    "horizon_days",
    "regime",
    "macro_clock",
    "transition_risk",
    "conditional_n",
    "conditional_median",
    "conditional_p10",
    "conditional_p90",
    "conditional_positive_rate",
    "tail_asymmetry",
    "directional_lean",
    "team_action",
    "planned_entry_time_et",
    "event_id",
    "consensus_source_url",
    "notes",
    "outcome_window_end_et",
    "realized_return",
    "outcome_recorded_at_et",
)


def main() -> int:
    config = yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))
    if config["status"] != "frozen":
        raise ValueError("Preregistration status must be frozen.")
    if config["regime_inputs"]["allowed_refit_during_competition"] is not False:
        raise ValueError("Competition-time refitting must remain disabled.")
    if config["recording"]["append_only"] is not True:
        raise ValueError("The live forecast log must remain append-only.")
    if config["forecast_rule"]["automatic_trade_trigger"] != "none":
        raise ValueError("No automatic trade trigger has been registered.")

    with LOG_PATH.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.reader(handle)
        header = tuple(next(reader))
        rows = list(reader)
    if header != REQUIRED_LOG_COLUMNS:
        raise ValueError("Live forecast log schema does not match the registration.")
    if rows:
        record_ids = [row[0] for row in rows]
        if any(not record_id for record_id in record_ids):
            raise ValueError("Every forecast row needs a record_id.")
        if len(record_ids) != len(set(record_ids)):
            raise ValueError("Forecast record_id values must be unique.")

    print("PASS  preregistration status is frozen")
    print("PASS  competition-time refit is disabled")
    print("PASS  log is append-only")
    print("PASS  live forecast schema")
    print(f"forecast rows: {len(rows)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
