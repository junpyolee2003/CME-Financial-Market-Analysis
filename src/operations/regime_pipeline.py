"""As-of operational regime run built on the frozen v2 model definition."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timezone
import hashlib
import importlib.util
import json
from pathlib import Path
import platform
from typing import Any, Mapping

import joblib
import numpy as np
import pandas as pd
import sklearn
import yaml
from sklearn.cluster import KMeans

from src.operations.manual_inputs import nth_us_business_day


ROOT = Path(__file__).resolve().parents[2]


class RegimePipelineError(RuntimeError):
    """Raised when an operational run cannot produce a defensible regime."""


@dataclass(frozen=True)
class RegimeRunConfig:
    path: Path
    raw: Mapping[str, Any]
    baseline: Mapping[str, Any]
    paths: Mapping[str, Path]


def _resolve(root: Path, value: str | Path) -> Path:
    path = Path(value)
    return path if path.is_absolute() else root / path


def load_config(path: Path) -> RegimeRunConfig:
    config_path = path.resolve()
    raw = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    baseline_path = _resolve(ROOT, raw["baseline_config"])
    baseline = yaml.safe_load(baseline_path.read_text(encoding="utf-8"))
    paths = {key: _resolve(ROOT, value) for key, value in raw["paths"].items()}
    return RegimeRunConfig(config_path, raw, baseline, paths)


def _load_script(module_name: str, filename: str):
    path = ROOT / "scripts" / filename
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise RegimePipelineError(f"cannot load script module: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def ensure_frozen_inputs(config: RegimeRunConfig) -> None:
    """Rebuild ignored frozen intermediates without changing versioned raw data."""
    if config.paths["frozen_inputs"].exists():
        return
    _load_script("legacy_seeds_runtime", "build_legacy_seeds.py").main()
    _load_script("offline_inputs_runtime", "build_offline_regime_inputs.py").main()
    if not config.paths["frozen_inputs"].exists():
        raise RegimePipelineError("frozen input rebuild did not create its output")


def load_frozen_reference(config: RegimeRunConfig) -> pd.DataFrame:
    """Apply the same macro snapshot as CI, including intentional missing rows.

    An existing generated CSV is not proof of a correct baseline. Reapply the
    versioned overlay in memory on every read without modifying source files.
    """
    ensure_frozen_inputs(config)
    base = pd.read_csv(config.paths["frozen_inputs"], encoding="utf-8-sig")
    overlay = _load_script("frozen_overlay_runtime", "apply_frozen_macro_targets.py")
    macro = overlay.load_frozen_macro()
    base = pd.concat(
        [base.loc[~base["Series"].isin(overlay.FROZEN_MACRO_SERIES)], macro],
        ignore_index=True,
    )
    base["Reference_Date"] = pd.to_datetime(base["Reference_Date"])
    return base.sort_values(["Series", "Reference_Date"]).reset_index(drop=True)


def _read_table(path: Path) -> pd.DataFrame:
    if path.suffix.lower() == ".parquet" and path.exists():
        return pd.read_parquet(path)
    csv_path = path if path.suffix.lower() == ".csv" else path.with_suffix(".csv")
    if csv_path.exists():
        return pd.read_csv(csv_path)
    parquet_path = path if path.suffix.lower() == ".parquet" else path.with_suffix(".parquet")
    if parquet_path.exists():
        return pd.read_parquet(parquet_path)
    raise FileNotFoundError(path)


def _standardize_extension(
    frame: pd.DataFrame,
    *,
    series_name: str,
    frequency: str,
    source: str,
    date_col: str = "date",
    value_col: str = "value",
    as_of: date,
) -> pd.DataFrame:
    result = frame[[date_col, value_col]].copy()
    result.columns = ["Reference_Date", "Value"]
    result["Reference_Date"] = pd.to_datetime(result["Reference_Date"], errors="coerce")
    result["Value"] = pd.to_numeric(result["Value"], errors="coerce")
    result = result.loc[result["Reference_Date"] <= pd.Timestamp(as_of)].dropna()
    result["Series"] = series_name
    result["Native_Frequency"] = frequency
    result["Source"] = source
    return result[["Series", "Reference_Date", "Value", "Native_Frequency", "Source"]]


def append_after_frozen(base: pd.DataFrame, extension: pd.DataFrame) -> pd.DataFrame:
    """Append only dates later than the frozen endpoint of each series."""
    pieces = [base.copy()]
    for series_name, frame in extension.groupby("Series"):
        frozen_dates = pd.to_datetime(
            base.loc[base["Series"] == series_name, "Reference_Date"], errors="coerce"
        )
        if frozen_dates.empty:
            raise RegimePipelineError(f"extension contains unknown series: {series_name}")
        pieces.append(frame.loc[pd.to_datetime(frame["Reference_Date"]) > frozen_dates.max()])
    result = pd.concat(pieces, ignore_index=True)
    result["Reference_Date"] = pd.to_datetime(result["Reference_Date"], errors="coerce")
    return (
        result.sort_values(["Series", "Reference_Date"])
        .drop_duplicates(["Series", "Reference_Date"], keep="last")
        .reset_index(drop=True)
    )


def _close_column(frame: pd.DataFrame) -> str:
    for column in ("Close", "Adj Close", "value"):
        if column in frame.columns:
            return column
    raise RegimePipelineError("Yahoo extension has no Close, Adj Close, or value column")


def _derived_macro_extensions(config: RegimeRunConfig, as_of: date) -> list[pd.DataFrame]:
    extensions: list[pd.DataFrame] = []
    for target, spec in config.raw.get("macro_value_extensions", {}).items():
        path = ROOT / "data" / "raw" / "fred" / f"{spec['series_id']}.csv"
        if not path.exists():
            continue
        raw = pd.read_csv(path)
        raw["date"] = pd.to_datetime(raw["date"], errors="coerce")
        raw["value"] = pd.to_numeric(raw["value"], errors="coerce")
        raw = raw.sort_values("date").dropna(subset=["date"])
        frequency = str(spec["frequency"])
        raw["period"] = raw["date"].dt.to_period(frequency)
        raw = raw.drop_duplicates("period", keep="last").set_index("period")
        raw = raw.reindex(pd.period_range(raw.index.min(), raw.index.max(), freq=frequency))
        raw["date"] = raw.index.to_timestamp()
        periods = int(spec["periods"])
        values = raw["value"] if periods == 0 else raw["value"].pct_change(periods, fill_method=None)
        dates = raw["date"]
        if spec.get("quarter_end"):
            dates = dates.dt.to_period("Q").dt.end_time.dt.normalize()
        shaped = pd.DataFrame({"date": dates, "value": values})
        extensions.append(
            _standardize_extension(
                shaped,
                series_name=target,
                frequency=str(spec["frequency"]),
                source=f"Operational_FRED_{spec['series_id']}",
                as_of=as_of,
            )
        )
    return extensions


def _claims_extension(config: RegimeRunConfig, as_of: date) -> pd.DataFrame | None:
    path = config.paths["alfred_output"] / "raw" / "ICSA_all_releases.parquet"
    if not path.exists():
        return None
    releases = pd.read_parquet(path)
    releases["realtime_start"] = pd.to_datetime(releases["realtime_start"], errors="coerce")
    releases["date"] = pd.to_datetime(releases["date"], errors="coerce")
    releases["value"] = pd.to_numeric(releases["value"], errors="coerce")
    latest = (
        releases.loc[releases["realtime_start"] <= pd.Timestamp(as_of)]
        .sort_values(["date", "realtime_start"])
        .drop_duplicates("date", keep="last")
    )
    latest["value_4w"] = latest["value"].rolling(4, min_periods=4).mean()
    return _standardize_extension(
        latest,
        series_name="Initial_Claims_4W_MA",
        frequency="W",
        source="Operational_ALFRED_ICSA_LatestVintage",
        date_col="date",
        value_col="value_4w",
        as_of=as_of,
    )


def build_reference_series(config: RegimeRunConfig, as_of: date) -> pd.DataFrame:
    base = load_frozen_reference(config)
    extensions: list[pd.DataFrame] = []

    market = _read_table(config.paths["market_output"] / "market_inputs_long.parquet")
    for series_id, target in config.raw["market_series_mapping"].items():
        subset = market.loc[market["series_id"] == series_id]
        if subset.empty:
            raise RegimePipelineError(f"missing operational market input: {series_id}")
        extensions.append(
            _standardize_extension(
                subset,
                series_name=target,
                frequency="D",
                source=f"Operational_Market_{series_id}",
                as_of=as_of,
            )
        )

    manual = _read_table(config.paths["manual_output"] / "manual_inputs_long.parquet")
    for series_id, target in config.raw["manual_series_mapping"].items():
        subset = manual.loc[manual["series_id"] == series_id]
        if subset.empty:
            raise RegimePipelineError(f"missing manual input: {series_id}")
        extensions.append(
            _standardize_extension(
                subset,
                series_name=target,
                frequency="M",
                source="Operational_Manual_ISM",
                as_of=as_of,
            )
        )

    for target, series_id in config.raw["daily_raw_extensions"].get("fred", {}).items():
        path = ROOT / "data" / "raw" / "fred" / f"{series_id}.csv"
        if path.exists():
            extensions.append(
                _standardize_extension(
                    pd.read_csv(path),
                    series_name=target,
                    frequency="D",
                    source=f"Versioned_FRED_{series_id}",
                    as_of=as_of,
                )
            )
    for target, filename in config.raw["daily_raw_extensions"].get("yfinance", {}).items():
        path = ROOT / "data" / "raw" / "yfinance" / filename
        if path.exists():
            frame = pd.read_csv(path)
            extensions.append(
                _standardize_extension(
                    frame,
                    series_name=target,
                    frequency="D",
                    source=f"Versioned_Yahoo_{filename}",
                    value_col=_close_column(frame),
                    as_of=as_of,
                )
            )

    extensions.extend(_derived_macro_extensions(config, as_of))
    claims = _claims_extension(config, as_of)
    if claims is not None:
        extensions.append(claims)

    result = base
    for extension in extensions:
        result = append_after_frozen(result, extension)
    expected = int(config.raw["model"]["expected_raw_series"])
    if result["Series"].nunique() != expected:
        raise RegimePipelineError(
            f"expected {expected} raw series, got {result['Series'].nunique()}"
        )
    return result.loc[result["Reference_Date"] <= pd.Timestamp(as_of)].reset_index(drop=True)


def _release_key(dates: pd.Series, frequency: str) -> pd.Series:
    values = pd.to_datetime(dates, errors="coerce")
    if frequency == "M":
        return values.dt.to_period("M").astype(str)
    if frequency == "Q":
        return values.dt.to_period("Q").astype(str)
    if frequency == "W":
        return values.dt.strftime("%Y-%m-%d")
    raise RegimePipelineError(f"unsupported release frequency: {frequency}")


def build_release_calendar(config: RegimeRunConfig, as_of: date) -> pd.DataFrame:
    frozen = pd.read_parquet(config.paths["frozen_calendar"])
    pieces = [frozen.assign(_layer=0)]
    frozen_snapshot = pd.Timestamp(config.baseline["source"]["snapshot_date"])

    def append_new_keys(frame: pd.DataFrame, dataset: str) -> None:
        frozen_keys = set(
            frozen.loc[frozen["Source_Dataset"] == dataset, "Release_Key"].astype(str)
        )
        available = pd.to_datetime(frame["Available_Date"], errors="coerce")
        new_rows = frame.loc[
            ~frame["Release_Key"].astype(str).isin(frozen_keys)
            & (available > frozen_snapshot)
        ]
        if not new_rows.empty:
            pieces.append(new_rows)

    path = config.paths["alfred_output"] / "release_calendar.parquet"
    if path.exists():
        operational = pd.read_parquet(path)
        for series_id, mapping in config.raw["alfred_calendar_mapping"].items():
            temp = operational.loc[operational["series_id"] == series_id].copy()
            if temp.empty:
                continue
            temp = pd.DataFrame(
                {
                    "Source_Dataset": mapping["source_dataset"],
                    "Release_Key": _release_key(temp["date"], mapping["frequency"]),
                    "Available_Date": pd.to_datetime(temp["first_release_date"]),
                    "Available_Date_Method": "ALFRED_initial_release_operational",
                    "_layer": 1,
                }
            )
            append_new_keys(temp, str(mapping["source_dataset"]))

    manual_specs = yaml.safe_load(config.paths["manual_config"].read_text(encoding="utf-8"))
    manual = _read_table(config.paths["manual_output"] / "manual_inputs_long.parquet")
    dataset_names = {
        "ISM_Manufacturing_PMI": "Manufacturing_PMI",
        "ISM_Services_PMI": "Services_PMI",
    }
    for series_id, dataset in dataset_names.items():
        temp = manual.loc[manual["series_id"] == series_id].copy()
        ordinal = int(manual_specs["series"][series_id]["release_business_day"])
        periods = pd.to_datetime(temp["date"]).dt.to_period("M")
        available = [nth_us_business_day(period + 1, ordinal) for period in periods]
        append_new_keys(
            pd.DataFrame(
                {
                    "Source_Dataset": dataset,
                    "Release_Key": periods.astype(str),
                    "Available_Date": pd.to_datetime(available),
                    "Available_Date_Method": "ISM_business_day_rule_operational",
                    "_layer": 1,
                }
            ),
            dataset,
        )

    result = pd.concat(pieces, ignore_index=True)
    result["Available_Date"] = pd.to_datetime(result["Available_Date"], errors="coerce")
    return (
        result.loc[result["Available_Date"] <= pd.Timestamp(as_of)]
        .sort_values(["Source_Dataset", "Release_Key", "_layer"])
        .drop_duplicates(["Source_Dataset", "Release_Key"], keep="last")
        .drop(columns="_layer")
        .reset_index(drop=True)
    )


def validate_input_status(
    config: RegimeRunConfig, *, as_of: date
) -> dict[str, pd.DataFrame]:
    market = _read_table(config.paths["market_output"] / "_status.parquet")
    manual = _read_table(config.paths["manual_output"] / "_status.parquet")
    alfred = _read_table(config.paths["alfred_output"] / "_status.parquet")
    problems: list[str] = []
    for name, frame in (("market", market), ("manual", manual), ("alfred", alfred)):
        status_cutoffs = set(frame["as_of"].dropna().astype(str))
        if status_cutoffs != {as_of.isoformat()}:
            problems.append(f"{name}: status as_of={sorted(status_cutoffs)}")
        bad = frame.loc[frame["status"] != "ok"]
        if not bad.empty:
            problems.append(f"{name}: {bad['series_id'].astype(str).tolist()}")
    if problems:
        raise RegimePipelineError("unhealthy inputs block regime calculation: " + "; ".join(problems))
    return {"market": market, "manual": manual, "alfred": alfred}


def effective_snapshot_date(status: Mapping[str, pd.DataFrame], as_of: date) -> date:
    market_dates = pd.to_datetime(status["market"]["end_date"], errors="coerce").dropna()
    if market_dates.empty:
        raise RegimePipelineError("market status has no end dates")
    return min(as_of, market_dates.max().date())


def build_views(
    reference: pd.DataFrame,
    calendar: pd.DataFrame,
    *,
    effective_date: date,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    release_module = _load_script("release_views_runtime", "build_offline_release_aware_views.py")
    aware = release_module.build_release_aware(reference, calendar)
    anchor = reference.loc[reference["Series"] == "Nasdaq100_Futures"].sort_values("Reference_Date")
    if anchor.empty:
        raise RegimePipelineError("Nasdaq100_Futures anchor is missing")
    if pd.Timestamp(effective_date) > anchor["Reference_Date"].max():
        raise RegimePipelineError("Nasdaq100 anchor is stale; cannot fabricate a new trading day")
    release_module.run_release_aware_qa(aware)
    daily, _, _ = release_module.build_daily_asof_view(aware)
    monthly = release_module.build_period_snapshot(daily, "M")
    daily_indexed = daily.set_index("Date")
    monthly_indexed = monthly.set_index("AsOf_Date").drop(columns="Period_End")
    return aware, daily_indexed, monthly_indexed


def fit_operational_kmeans(
    statistical_state: pd.DataFrame,
    *,
    train_end: pd.Timestamp,
    target_year: int,
    expected_train_rows: int,
    n_clusters: int,
    labels: Mapping[int, str],
) -> tuple[pd.DataFrame, KMeans, pd.DataFrame]:
    train = statistical_state.loc[statistical_state.index <= train_end].dropna().copy()
    target = statistical_state.loc[statistical_state.index.year == target_year].dropna().copy()
    if len(train) != expected_train_rows:
        raise RegimePipelineError(
            f"calibration sample changed: expected {expected_train_rows}, got {len(train)}"
        )
    model = KMeans(n_clusters=n_clusters, random_state=42, n_init=50).fit(train)
    distances = model.transform(target)
    ordered = np.sort(distances, axis=1)
    result = pd.DataFrame(index=target.index)
    result["Cluster"] = model.predict(target)
    result["KMeans_Macro_Regime"] = result["Cluster"].map(labels)
    result["Cluster_Distance"] = ordered[:, 0]
    result["KMeans_Confidence"] = (ordered[:, 1] - ordered[:, 0]) / (ordered[:, 1] + 1e-9)
    return result, model, train


def _save_frame(frame: pd.DataFrame, stem: Path, *, index: bool = False) -> None:
    stem.parent.mkdir(parents=True, exist_ok=True)
    frame.to_parquet(stem.with_suffix(".parquet"), index=index)
    frame.to_csv(stem.with_suffix(".csv"), index=index, encoding="utf-8-sig")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run_regime(
    config: RegimeRunConfig,
    *,
    as_of: date,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    status = validate_input_status(config, as_of=as_of)
    effective = effective_snapshot_date(status, as_of)
    reference = build_reference_series(config, as_of)
    calendar = build_release_calendar(config, as_of)
    aware, daily, monthly = build_views(reference, calendar, effective_date=effective)

    feature_module = _load_script("feature_runtime", "build_offline_feature_library.py")
    final_module = _load_script("final_regime_runtime", "build_offline_final_regime.py")
    features, registry, _, _ = feature_module.build_feature_library(daily, monthly)
    macro_features, market_confirmation, _ = feature_module.run_feature_qa(features, registry)
    expected_features = int(config.raw["model"]["expected_features"])
    if features.shape[1] != expected_features:
        raise RegimePipelineError(f"expected {expected_features} features, got {features.shape[1]}")

    train_end = pd.Timestamp(config.baseline["sample"]["calibration_end"])
    final_module.TRAIN_END = train_end
    final_module.TARGET_YEAR = effective.year
    treasury = final_module.build_treasury_factors(features)
    yield_factors = treasury["yield_macro_factors"]
    macro_state = final_module.build_macro_state(features, yield_factors)["macro_state"]
    statistical_state = final_module.build_statistical_state(features, yield_factors)["statistical_state"]
    expected_dimensions = int(config.raw["model"]["expected_state_dimensions"])
    if statistical_state.shape[1] != expected_dimensions:
        raise RegimePipelineError(
            f"expected {expected_dimensions} state dimensions, got {statistical_state.shape[1]}"
        )
    labels = {int(key): value for key, value in config.baseline["statistical_engine"]["kmeans"]["labels"].items()}
    kmeans, model, train = fit_operational_kmeans(
        statistical_state,
        train_end=train_end,
        target_year=effective.year,
        expected_train_rows=int(config.raw["model"]["expected_calibration_observations"]),
        n_clusters=int(config.baseline["statistical_engine"]["kmeans"]["selected_k"]),
        labels=labels,
    )
    regime, _ = final_module.build_final_regime(
        features, market_confirmation, macro_state, kmeans
    )
    regime = regime.loc[regime.index <= pd.Timestamp(effective)].copy()
    if regime.empty:
        raise RegimePipelineError("no target-year regime rows were produced")

    output_dir = config.paths["output_root"] / as_of.isoformat()
    names = config.raw["output_files"]
    reference_output = reference.assign(
        Reference_Date=reference["Reference_Date"].dt.strftime("%Y-%m-%d")
    )
    _save_frame(reference_output, output_dir / names["reference_series"])
    _save_frame(calendar, output_dir / names["release_calendar"])
    _save_frame(daily.reset_index(), output_dir / names["daily_view"])
    _save_frame(monthly.reset_index(), output_dir / names["monthly_view"])
    _save_frame(features.reset_index(), output_dir / names["features"])
    _save_frame(macro_state.reset_index(), output_dir / names["macro_state"])
    _save_frame(statistical_state.reset_index(), output_dir / names["statistical_state"])
    _save_frame(regime.reset_index(), output_dir / names["regime_history"])
    _save_frame(regime.tail(1).reset_index(), output_dir / names["latest_regime"])

    freshness = (
        reference.sort_values("Reference_Date")
        .groupby("Series", as_index=False)
        .tail(1)[["Series", "Reference_Date", "Source"]]
        .sort_values("Series")
        .reset_index(drop=True)
    )
    freshness["age_calendar_days"] = (
        pd.Timestamp(effective) - pd.to_datetime(freshness["Reference_Date"])
    ).dt.days
    _save_frame(freshness, output_dir / names["input_freshness"])
    joblib.dump(model, output_dir / "kmeans_model.joblib")

    manifest = {
        "pipeline_id": config.raw["pipeline_id"],
        "baseline_id": config.baseline["baseline_id"],
        "requested_as_of": as_of.isoformat(),
        "effective_snapshot_date": effective.isoformat(),
        "generated_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "calibration_end": train_end.date().isoformat(),
        "calibration_rows": len(train),
        "calibration_sha256": hashlib.sha256(
            pd.util.hash_pandas_object(train, index=True).values.tobytes()
        ).hexdigest(),
        "raw_series": int(reference["Series"].nunique()),
        "feature_count": int(features.shape[1]),
        "target_year_rows": int(len(regime)),
        "latest_regime": str(regime.iloc[-1]["Final_Regime"]),
        "latest_confidence": float(regime.iloc[-1]["Final_Confidence"]),
        "config_sha256": _sha256(config.path),
        "baseline_config_sha256": _sha256(_resolve(ROOT, config.raw["baseline_config"])),
        "runtime": {
            "python": platform.python_version(),
            "pandas": pd.__version__,
            "numpy": np.__version__,
            "scikit_learn": sklearn.__version__,
        },
        "notes": [
            "The 2009-11 through 2025-12 calibration sample is fixed.",
            "A later effective snapshot date carries forward series with no newer observation.",
            "Frozen verification scripts and artifacts are not modified by this run.",
        ],
    }
    (output_dir / names["manifest"]).write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return regime, manifest
