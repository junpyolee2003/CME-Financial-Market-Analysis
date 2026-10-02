"""Part 2 Pass 2 PIT-safe SEC fundamental relationship research.

This module studies company filing events for the current governed proxy cohort.
It never reconstructs historical NDX membership, applies QQQ weights backward,
or emits a score, position, strategy, or directional recommendation.
"""

from __future__ import annotations

from datetime import date
from hashlib import sha256
import importlib.metadata
import json
from pathlib import Path
import platform
import subprocess
from typing import Any, Iterable, Mapping

import numpy as np
import pandas as pd
import statsmodels.api as sm
import yaml

from src.analysis.conditional_returns import prepare_prices
from src.nq.macro_relationship import benjamini_hochberg
from src.nq.providers.base import atomic_csv, atomic_json, utc_now


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = ROOT / "config/nq_part2_pass2_v1.yaml"
FEATURES = (
    "revenue_yoy", "eps_yoy", "operating_income_yoy", "operating_margin",
    "operating_margin_change", "net_margin", "free_cash_flow",
    "free_cash_flow_yoy", "shares_outstanding_growth",
)
HORIZONS = (1, 3, 5, 10, 20)
PRIMARY_HORIZONS = (5, 10)
COHORT = "CURRENT_PROXY_COHORT"
SURVIVORSHIP_STATUS = "DEFERRED_SURVIVORSHIP_RISK"
NORMALIZATION_METHOD = "EXPANDING_WITHIN_TICKER_ROBUST_Z_PRIOR_ONLY"
DEFAULT_CLIP_LIMIT = 10.0
P_VALUE_FLOOR = np.finfo(float).tiny

EVENT_COLUMNS = [
    "event_id", "ticker", "company", "form", "fiscal_year", "fiscal_period",
    "period_start", "period_end", "filing_date", "accepted_at", "available_at",
    "signal_date", "accession_number", "feature", "raw_feature_value",
    "research_feature_value", "research_feature_value_unclipped", "normalization_method",
    "normalization_history_n", "normalization_center", "normalization_scale",
    "normalization_scale_method", "normalization_clipped", "feature_quality_flag",
    "point_in_time_status", "backtest_allowed", "source", "source_role",
    "cohort_definition", "historical_index_membership_claim", "survivorship_status",
]
EXCLUSION_COLUMNS = [
    "ticker", "feature", "fiscal_year", "fiscal_period", "period_end",
    "available_at", "accession_number", "reason", "details",
]
REVISION_COLUMNS = [
    "ticker", "normalized_metric", "fiscal_period", "period_start", "period_end", "unit",
    "original_raw_value", "later_raw_value", "original_available_at", "later_available_at",
    "original_accession_number", "later_accession_number", "classification",
    "absolute_change", "relative_change_if_valid",
]
OUTCOME_COLUMNS = EVENT_COLUMNS + [
    "horizon_days", "entry_date", "entry_lag_calendar_days", "entry_close",
    "exit_date", "exit_close", "forward_return", "maximum_adverse_excursion",
    "maximum_favorable_excursion", "outcome_valid", "return_roll_suspect",
    "volume_roll_suspect", "price_source", "price_source_role",
    "valid_for_exact_futures_pnl",
]


class Part2Pass2Error(RuntimeError):
    """Research cannot proceed without violating Pass 2 governance."""


def load_config(path: Path = DEFAULT_CONFIG) -> dict[str, Any]:
    config = yaml.safe_load(path.read_text(encoding="utf-8"))
    if config.get("schema_version") != 1 or config.get("part") != 2 or config.get("pass") != 2:
        raise Part2Pass2Error("Pass 2 config must declare schema_version=1, part=2, pass=2")
    if tuple(config["features"]) != FEATURES or tuple(config["returns"]["horizons_trading_days"]) != HORIZONS:
        raise Part2Pass2Error("Pass 2 feature/horizon family changed")
    if str(config["research_sample"]["end"]) != "2025-12-31" or str(config["research_sample"]["oos_start"]) != "2026-01-01":
        raise Part2Pass2Error("2026 must remain outside research fitting and outcomes")
    scope = config["scope"]
    if any(scope[name] for name in ("historical_ndx_aggregate", "trading_strategy", "directional_recommendation", "composite_fundamental_score", "alpha_network_calls")):
        raise Part2Pass2Error("Pass 2 scope cannot enable aggregate, strategy, score, or Alpha network work")
    return config


def _event_id(row: Mapping[str, Any], feature: str) -> str:
    token = "|".join(str(row.get(name, "")) for name in ("ticker", "accession_number", "period_end", "available_at"))
    return sha256(f"{token}|{feature}".encode("utf-8")).hexdigest()[:24]


def _exclusion(row: Mapping[str, Any], feature: str, reason: str, details: str) -> dict[str, Any]:
    return {
        "ticker": row.get("ticker", ""), "feature": feature,
        "fiscal_year": row.get("fiscal_year", ""), "fiscal_period": row.get("fiscal_period", ""),
        "period_end": row.get("period_end", pd.NaT), "available_at": row.get("available_at", pd.NaT),
        "accession_number": row.get("accession_number", ""), "reason": reason, "details": details,
    }


def canonicalize_fundamentals(
    fundamentals: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, dict[str, int]]:
    """Keep the first-known value for each economic identity and audit later filings."""

    required = {
        "ticker", "company", "form", "fiscal_year", "fiscal_period", "period_start",
        "period_end", "filing_date", "accepted_at", "accession_number", "raw_value",
        "normalized_metric", "unit", "source", "source_role", "point_in_time_safe", "backtest_allowed",
    }
    missing = sorted(required.difference(fundamentals.columns))
    if missing:
        raise Part2Pass2Error(f"fundamentals missing columns: {missing}")
    frame = fundamentals.copy()
    frame["accepted_at"] = pd.to_datetime(frame["accepted_at"], errors="coerce", utc=True)
    frame["filing_date"] = pd.to_datetime(frame["filing_date"], errors="coerce", utc=True)
    frame["available_at"] = frame["accepted_at"].fillna(frame["filing_date"])
    frame["period_start"] = pd.to_datetime(frame["period_start"], errors="coerce")
    frame["period_end"] = pd.to_datetime(frame["period_end"], errors="coerce")
    frame["raw_value"] = pd.to_numeric(frame["raw_value"], errors="coerce")
    form = frame["form"].astype(str).str.upper()
    period = frame["fiscal_period"].astype(str).str.upper()
    frame["period_kind"] = np.where(form.str.startswith(("10-K", "20-F", "40-F")) | period.eq("FY"), "ANNUAL", "QUARTERLY")
    frame["duration_days"] = (frame["period_end"] - frame["period_start"]).dt.days
    valid = (
        frame["available_at"].notna() & frame["period_end"].notna() & frame["raw_value"].notna()
        & frame["point_in_time_safe"].astype(bool) & frame["backtest_allowed"].astype(bool)
    )
    exclusions = [
        _exclusion(row, str(row.get("normalized_metric", "")), "PIT_OR_VALUE_INVALID", "Missing accepted/filing availability, period, numeric value, or PIT permission.")
        for row in frame.loc[~valid].to_dict("records")
    ]
    frame = frame.loc[valid].copy()
    economic_identity = [
        "ticker", "normalized_metric", "period_start", "period_end", "fiscal_period", "unit",
    ]
    frame = frame.sort_values(economic_identity + ["available_at", "filing_date", "accession_number"], na_position="last")
    alias_keys = economic_identity + ["available_at", "accession_number"]
    duplicate = frame.duplicated(alias_keys, keep="first")
    exclusions.extend(
        _exclusion(row, str(row["normalized_metric"]), "DUPLICATE_XBRL_ALIAS", "Duplicate economic observation from an additional XBRL alias.")
        for row in frame.loc[duplicate].to_dict("records")
    )
    deduplicated = frame.loc[~duplicate].copy()
    primary_indices: list[Any] = []
    revisions: list[dict[str, Any]] = []
    repeated_count = revision_count = 0
    for _, group in deduplicated.groupby(economic_identity, sort=False, dropna=False):
        ordered = group.sort_values(["available_at", "filing_date", "accession_number"], na_position="last")
        original = ordered.iloc[0]
        primary_indices.append(original.name)
        original_value = float(original["raw_value"])
        for _, later in ordered.iloc[1:].iterrows():
            later_value = float(later["raw_value"])
            same_value = bool(np.isclose(later_value, original_value, rtol=1.0e-12, atol=0.0, equal_nan=False))
            classification = "REPEATED_DISCLOSURE_SAME_VALUE" if same_value else "LATER_REVISION_OR_RESTATEMENT"
            repeated_count += int(same_value)
            revision_count += int(not same_value)
            change = later_value - original_value
            revisions.append({
                "ticker": original["ticker"], "normalized_metric": original["normalized_metric"],
                "fiscal_period": original["fiscal_period"], "period_start": original["period_start"],
                "period_end": original["period_end"], "unit": original["unit"],
                "original_raw_value": original_value, "later_raw_value": later_value,
                "original_available_at": original["available_at"], "later_available_at": later["available_at"],
                "original_accession_number": original["accession_number"],
                "later_accession_number": later["accession_number"],
                "classification": classification, "absolute_change": abs(change),
                "relative_change_if_valid": change / abs(original_value) if original_value != 0 else np.nan,
            })
            exclusions.append(_exclusion(
                later.to_dict(), str(later["normalized_metric"]), classification,
                "Later disclosure is retained in the revision audit but excluded from primary feature events.",
            ))
    primary = deduplicated.loc[primary_indices].sort_values(["ticker", "available_at", "normalized_metric", "period_end"]).reset_index(drop=True)
    stats = {
        "raw_economic_observation_count": int(len(frame)),
        "canonical_economic_observation_count": int(len(primary)),
        "repeated_disclosure_count": repeated_count,
        "revision_restatement_count": revision_count,
    }
    return (
        primary,
        pd.DataFrame(exclusions, columns=EXCLUSION_COLUMNS),
        pd.DataFrame(revisions, columns=REVISION_COLUMNS),
        stats,
    )


def _base_event(row: Mapping[str, Any], feature: str, value: float, available_at: pd.Timestamp | None = None) -> dict[str, Any]:
    event = {name: row.get(name, "") for name in (
        "ticker", "company", "form", "fiscal_year", "fiscal_period", "period_start",
        "period_end", "filing_date", "accepted_at", "accession_number", "source", "source_role",
    )}
    availability = pd.Timestamp(available_at if available_at is not None else row["available_at"])
    event.update({
        "available_at": availability,
        "signal_date": availability.tz_convert("UTC").normalize().tz_localize(None),
        "feature": feature,
        "raw_feature_value": float(value),
        "research_feature_value": np.nan,
        "research_feature_value_unclipped": np.nan,
        "normalization_method": NORMALIZATION_METHOD,
        "normalization_history_n": 0,
        "normalization_center": np.nan,
        "normalization_scale": np.nan,
        "normalization_scale_method": "UNAVAILABLE",
        "normalization_clipped": False,
        "feature_quality_flag": "SPLIT_SENSITIVE_SHARE_COUNT" if feature == "shares_outstanding_growth" else "",
        "point_in_time_status": "PIT_SAFE",
        "backtest_allowed": True,
        "cohort_definition": COHORT,
        "historical_index_membership_claim": False,
        "survivorship_status": SURVIVORSHIP_STATUS,
    })
    event["event_id"] = _event_id(event, feature)
    return event


def _comparable(current: Mapping[str, Any], prior: Mapping[str, Any], tolerance_days: int) -> bool:
    if str(current.get("period_kind")) != str(prior.get("period_kind")):
        return False
    if str(current.get("fiscal_period")) != str(prior.get("fiscal_period")):
        return False
    current_duration, prior_duration = current.get("duration_days"), prior.get("duration_days")
    if pd.notna(current_duration) and pd.notna(prior_duration) and abs(float(current_duration) - float(prior_duration)) > tolerance_days:
        return False
    return True


def _growth_events(
    observations: pd.DataFrame,
    *,
    feature: str,
    tolerance_days: int,
    near_zero: float,
    eps_feature: bool = False,
    difference: bool = False,
    require_positive: bool = False,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    events: list[dict[str, Any]] = []
    exclusions: list[dict[str, Any]] = []
    for ticker, group in observations.groupby("ticker", sort=True):
        ordered = group.sort_values(["available_at", "period_end"])
        records = ordered.to_dict("records")
        for current in records:
            fiscal_year = pd.to_numeric(current.get("fiscal_year"), errors="coerce")
            candidates = [
                prior for prior in records
                if pd.notna(fiscal_year)
                and pd.to_numeric(prior.get("fiscal_year"), errors="coerce") == fiscal_year - 1
                and pd.Timestamp(prior["available_at"]) <= pd.Timestamp(current["available_at"])
                and _comparable(current, prior, tolerance_days)
            ]
            if not candidates:
                reason = "INCOMPATIBLE_FISCAL_PERIOD" if any(
                    pd.to_numeric(prior.get("fiscal_year"), errors="coerce") == fiscal_year - 1 for prior in records
                ) else "MISSING_PRIOR_YEAR_COMPARATOR"
                exclusions.append(_exclusion(current, feature, reason, "A prior-year observation with the same period type/label and comparable duration is required."))
                continue
            prior = sorted(candidates, key=lambda row: (pd.Timestamp(row["available_at"]), pd.Timestamp(row["period_end"])))[-1]
            denominator = float(prior["raw_value"])
            current_value = float(current["raw_value"])
            if require_positive and (denominator <= 0 or current_value <= 0):
                exclusions.append(_exclusion(current, feature, "NONPOSITIVE_REVENUE", "Revenue growth requires positive current and prior revenue."))
                continue
            if not difference and abs(denominator) <= near_zero:
                exclusions.append(_exclusion(current, feature, "NEAR_ZERO_DENOMINATOR", "Prior-year denominator is too close to zero for a stable growth rate."))
                continue
            if eps_feature and np.sign(denominator) != np.sign(current_value):
                exclusions.append(_exclusion(current, feature, "EPS_SIGN_CROSSING", "EPS crossed zero; ratio growth is not economically stable."))
                continue
            value = current_value - denominator if difference else current_value / abs(denominator) - 1.0
            events.append(_base_event(current, feature, value))
    return events, exclusions


def _margin_events(
    frame: pd.DataFrame,
    *,
    numerator_metric: str,
    feature: str,
    extreme_margin: float,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    keys = ["ticker", "fiscal_year", "fiscal_period", "period_kind", "period_start", "period_end"]
    numerator = frame.loc[frame["normalized_metric"].eq(numerator_metric)].sort_values("available_at").drop_duplicates(keys, keep="last")
    revenue = frame.loc[frame["normalized_metric"].eq("revenue")].sort_values("available_at").drop_duplicates(keys, keep="last")
    paired = numerator.merge(revenue, on=keys, suffixes=("_num", "_rev"), how="left")
    events: list[dict[str, Any]] = []
    exclusions: list[dict[str, Any]] = []
    for row in paired.to_dict("records"):
        base = {name: row.get(f"{name}_num", row.get(name, "")) for name in frame.columns}
        base.update({name: row.get(name) for name in keys})
        if pd.isna(row.get("raw_value_rev")):
            exclusions.append(_exclusion(base, feature, "INCOMPATIBLE_MARGIN_PERIOD", "No revenue observation exists for the exact numerator fiscal period."))
            continue
        revenue_value = float(row["raw_value_rev"])
        if revenue_value <= 0:
            exclusions.append(_exclusion(base, feature, "NONPOSITIVE_REVENUE", "Margin denominator must be positive revenue."))
            continue
        margin = float(row["raw_value_num"]) / revenue_value
        availability = max(pd.Timestamp(row["available_at_num"]), pd.Timestamp(row["available_at_rev"]))
        base["available_at"] = availability
        if abs(margin) > extreme_margin:
            exclusions.append(_exclusion(base, feature, "EXTREME_MARGIN", f"Absolute margin exceeded {extreme_margin}."))
            continue
        events.append(_base_event(base, feature, margin, availability))
    return events, exclusions


def _normalize_events(
    events: pd.DataFrame,
    *,
    minimum_prior_history: int,
    robust_scale_relative_floor: float = 1.0e-8,
    clip_limit: float = DEFAULT_CLIP_LIMIT,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    result = events.sort_values(["feature", "ticker", "available_at", "period_end", "event_id"]).reset_index(drop=True).copy()
    result["research_feature_value"] = np.nan
    result["research_feature_value_unclipped"] = np.nan
    result["normalization_center"] = np.nan
    result["normalization_scale"] = np.nan
    result["normalization_scale_method"] = "UNAVAILABLE"
    result["normalization_clipped"] = False
    exclusions: list[dict[str, Any]] = []
    for (_, _), indices in result.groupby(["feature", "ticker"], sort=True).groups.items():
        history: list[float] = []
        for index in indices:
            value = float(result.at[index, "raw_feature_value"])
            n = len(history)
            result.at[index, "normalization_history_n"] = n
            required_history = max(2, minimum_prior_history)
            if n < required_history:
                exclusions.append(_exclusion(result.loc[index].to_dict(), str(result.at[index, "feature"]), "INSUFFICIENT_NORMALIZATION_HISTORY", f"Requires {required_history} prior observations; found {n}."))
            else:
                history_values = np.asarray(history, dtype=float)
                center = float(np.median(history_values))
                mad_scale = float(1.4826 * np.median(np.abs(history_values - center)))
                relative_floor = float(robust_scale_relative_floor * max(1.0, float(np.median(np.abs(history_values)))))
                scale = mad_scale
                method = "MAD_X_1.4826"
                if not np.isfinite(scale) or scale < relative_floor:
                    q25, q75 = np.quantile(history_values, [0.25, 0.75])
                    scale = float((q75 - q25) / 1.349)
                    method = "IQR_DIV_1.349_FALLBACK"
                result.at[index, "normalization_center"] = center
                result.at[index, "normalization_scale"] = scale if np.isfinite(scale) else np.nan
                result.at[index, "normalization_scale_method"] = method
                if not np.isfinite(scale) or scale < relative_floor:
                    result.at[index, "normalization_scale_method"] = "INSUFFICIENT_ROBUST_VARIATION"
                    exclusions.append(_exclusion(result.loc[index].to_dict(), str(result.at[index, "feature"]), "INSUFFICIENT_ROBUST_VARIATION", f"MAD and IQR scales were below the prior-only relative floor {relative_floor:.12g}."))
                else:
                    robust_z = (value - center) / scale
                    clipped = float(np.clip(robust_z, -clip_limit, clip_limit))
                    result.at[index, "research_feature_value_unclipped"] = robust_z
                    result.at[index, "research_feature_value"] = clipped
                    was_clipped = not np.isclose(robust_z, clipped)
                    result.at[index, "normalization_clipped"] = was_clipped
                    if was_clipped:
                        exclusions.append(_exclusion(result.loc[index].to_dict(), str(result.at[index, "feature"]), "ROBUST_Z_CLIPPED_FOR_INFERENCE", f"Prior-only robust z-score {robust_z:.12g} was clipped to the fixed ±{clip_limit:g} inference cap."))
            history.append(value)
    return result[EVENT_COLUMNS], pd.DataFrame(exclusions, columns=EXCLUSION_COLUMNS)


def build_fundamental_events(
    fundamentals: pd.DataFrame,
    *,
    research_start: date,
    research_end: date,
    minimum_prior_history: int = 4,
    robust_scale_relative_floor: float = 1.0e-8,
    normalization_clip_limit: float = DEFAULT_CLIP_LIMIT,
    comparable_duration_tolerance_days: int = 45,
    near_zero_denominator: float = 1.0e-12,
    extreme_margin_absolute: float = 5.0,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, dict[str, int]]:
    canonical, initial_exclusions, revision_audit, canonicalization_stats = canonicalize_fundamentals(fundamentals)
    if canonical.empty:
        return pd.DataFrame(columns=EVENT_COLUMNS), initial_exclusions, revision_audit, canonicalization_stats
    if pd.to_datetime(canonical["available_at"], utc=True).dt.year.ge(2026).any():
        canonical = canonical.loc[pd.to_datetime(canonical["available_at"], utc=True).dt.date.le(research_end)].copy()

    all_events: list[dict[str, Any]] = []
    all_exclusions = initial_exclusions.to_dict("records")
    metric_specs = (
        ("revenue", "revenue_yoy", False, True),
        ("operating_income", "operating_income_yoy", False, False),
        ("free_cash_flow", "free_cash_flow_yoy", False, False),
        ("shares_outstanding", "shares_outstanding_growth", False, False),
    )
    for metric, feature, is_eps, require_positive in metric_specs:
        events, exclusions = _growth_events(
            canonical.loc[canonical["normalized_metric"].eq(metric)],
            feature=feature, tolerance_days=comparable_duration_tolerance_days,
            near_zero=near_zero_denominator, eps_feature=is_eps,
            require_positive=require_positive,
        )
        all_events.extend(events)
        all_exclusions.extend(exclusions)

    eps = canonical.loc[canonical["normalized_metric"].isin(["diluted_eps", "basic_eps"])].copy()
    eps["_preference"] = eps["normalized_metric"].map({"diluted_eps": 0, "basic_eps": 1})
    eps_keys = ["ticker", "fiscal_year", "fiscal_period", "period_start", "period_end", "available_at", "accession_number"]
    eps = eps.sort_values(eps_keys + ["_preference"]).drop_duplicates(eps_keys, keep="first")
    events, exclusions = _growth_events(
        eps, feature="eps_yoy", tolerance_days=comparable_duration_tolerance_days,
        near_zero=near_zero_denominator, eps_feature=True,
    )
    all_events.extend(events)
    all_exclusions.extend(exclusions)

    operating_margins, exclusions = _margin_events(
        canonical, numerator_metric="operating_income", feature="operating_margin",
        extreme_margin=extreme_margin_absolute,
    )
    all_events.extend(operating_margins)
    all_exclusions.extend(exclusions)
    net_margins, exclusions = _margin_events(
        canonical, numerator_metric="net_income", feature="net_margin",
        extreme_margin=extreme_margin_absolute,
    )
    all_events.extend(net_margins)
    all_exclusions.extend(exclusions)

    if operating_margins:
        margin_frame = pd.DataFrame(operating_margins).rename(columns={"raw_feature_value": "raw_value"})
        margin_frame["period_kind"] = np.where(margin_frame["form"].astype(str).str.upper().str.startswith(("10-K", "20-F", "40-F")) | margin_frame["fiscal_period"].astype(str).str.upper().eq("FY"), "ANNUAL", "QUARTERLY")
        margin_frame["duration_days"] = (pd.to_datetime(margin_frame["period_end"]) - pd.to_datetime(margin_frame["period_start"])).dt.days
        events, exclusions = _growth_events(
            margin_frame, feature="operating_margin_change",
            tolerance_days=comparable_duration_tolerance_days,
            near_zero=near_zero_denominator,
            difference=True,
        )
        all_events.extend(events)
        all_exclusions.extend(exclusions)

    for row in canonical.loc[canonical["normalized_metric"].eq("free_cash_flow")].to_dict("records"):
        all_events.append(_base_event(row, "free_cash_flow", float(row["raw_value"])))

    event_frame = pd.DataFrame(all_events)
    if event_frame.empty:
        return pd.DataFrame(columns=EVENT_COLUMNS), pd.DataFrame(all_exclusions, columns=EXCLUSION_COLUMNS), revision_audit, canonicalization_stats
    event_frame = event_frame.drop_duplicates(["event_id"], keep="last")
    normalized, normalization_exclusions = _normalize_events(
        event_frame,
        minimum_prior_history=minimum_prior_history,
        robust_scale_relative_floor=robust_scale_relative_floor,
        clip_limit=normalization_clip_limit,
    )
    all_exclusions.extend(normalization_exclusions.to_dict("records"))
    available_dates = pd.to_datetime(normalized["available_at"], utc=True).dt.date
    normalized = normalized.loc[available_dates.between(research_start, research_end)].reset_index(drop=True)
    if pd.to_datetime(normalized["available_at"], utc=True).dt.year.ge(2026).any():
        raise Part2Pass2Error("2026 fundamental information entered the research event panel")
    exclusions_frame = pd.DataFrame(all_exclusions, columns=EXCLUSION_COLUMNS).drop_duplicates().reset_index(drop=True)
    canonicalization_stats["canonical_primary_feature_event_count"] = int(normalized["event_id"].nunique())
    return normalized, exclusions_frame, revision_audit, canonicalization_stats


def load_suspect_dates(path: Path, ticker: str = "NQ=F") -> set[pd.Timestamp]:
    frame = pd.read_csv(path, encoding="utf-8-sig")
    if not {"ticker", "date"}.issubset(frame.columns):
        raise Part2Pass2Error("roll-suspect file missing ticker/date")
    return set(pd.to_datetime(frame.loc[frame["ticker"].eq(ticker), "date"], errors="coerce").dropna().dt.normalize())


def attach_forward_returns(
    events: pd.DataFrame,
    prices: pd.DataFrame,
    *,
    horizons: Iterable[int] = HORIZONS,
    research_end: date,
    return_suspects: set[pd.Timestamp] | None = None,
    volume_suspects: set[pd.Timestamp] | None = None,
) -> pd.DataFrame:
    horizon_values = tuple(int(value) for value in horizons)
    if horizon_values != HORIZONS:
        raise Part2Pass2Error(f"horizons must remain {HORIZONS}")
    price = prepare_prices(prices)
    price = price.loc[price["date"].dt.date.le(research_end)].reset_index(drop=True)
    price_dates = pd.DatetimeIndex(price["date"])
    return_dates, volume_dates = return_suspects or set(), volume_suspects or set()
    rows: list[dict[str, Any]] = []
    for event in events.to_dict("records"):
        signal_date = pd.Timestamp(event["signal_date"]).normalize()
        entry_position = int(price_dates.searchsorted(signal_date, side="right"))
        entry_valid = entry_position < len(price)
        entry_date = price_dates[entry_position] if entry_valid else pd.NaT
        for horizon in horizon_values:
            exit_position = entry_position + horizon if entry_valid else len(price)
            valid = entry_valid and exit_position < len(price)
            exit_date = price_dates[exit_position] if valid else pd.NaT
            entry_close = float(price.iloc[entry_position]["Close"]) if entry_valid else np.nan
            exit_close = float(price.iloc[exit_position]["Close"]) if valid else np.nan
            valid = bool(valid and entry_close > 0 and exit_close > 0 and pd.Timestamp(exit_date).date() <= research_end)
            path = price.iloc[entry_position + 1 : exit_position + 1]["Close"].astype(float) if valid else pd.Series(dtype=float)
            path_returns = path / entry_close - 1.0 if valid else pd.Series(dtype=float)
            window_dates = set(price_dates[entry_position : exit_position + 1].normalize()) if valid else set()
            rows.append({
                **event,
                "horizon_days": horizon,
                "entry_date": entry_date if entry_valid else pd.NaT,
                "entry_lag_calendar_days": int((entry_date - signal_date).days) if entry_valid else np.nan,
                "entry_close": entry_close,
                "exit_date": exit_date if valid else pd.NaT,
                "exit_close": exit_close if valid else np.nan,
                "forward_return": float(exit_close / entry_close - 1.0) if valid else np.nan,
                "maximum_adverse_excursion": float(min(0.0, path_returns.min())) if not path_returns.empty else np.nan,
                "maximum_favorable_excursion": float(max(0.0, path_returns.max())) if not path_returns.empty else np.nan,
                "outcome_valid": valid,
                "return_roll_suspect": bool(window_dates & return_dates),
                "volume_roll_suspect": bool(window_dates & volume_dates),
                "price_source": "Yahoo NQ=F",
                "price_source_role": "CONTINUOUS_AUXILIARY",
                "valid_for_exact_futures_pnl": False,
            })
    result = pd.DataFrame(rows, columns=OUTCOME_COLUMNS)
    exits = pd.to_datetime(result["exit_date"], errors="coerce") if not result.empty else pd.Series(dtype="datetime64[ns]")
    if not exits.empty and exits.dt.year.ge(2026).any():
        raise Part2Pass2Error("2026 outcomes leaked into Part 2 research")
    return result.sort_values(["signal_date", "ticker", "feature", "horizon_days"]).reset_index(drop=True)


def _clustered_fit(sample: pd.DataFrame, confidence_level: float) -> dict[str, Any]:
    design = sm.add_constant(sample["research_feature_value"].astype(float).rename("feature_value"), has_constant="add")
    groups = np.column_stack([
        pd.Categorical(sample["ticker"]).codes,
        pd.Categorical(pd.to_datetime(sample["signal_date"]).dt.to_period("M").astype(str)).codes,
    ])
    try:
        model = sm.OLS(sample["forward_return"].astype(float), design).fit(
            cov_type="cluster", cov_kwds={"groups": groups, "use_correction": True}
        )
        interval = model.conf_int(alpha=1.0 - confidence_level).loc["feature_value"]
        coefficient = float(model.params["feature_value"])
        p_value = max(float(model.pvalues["feature_value"]), P_VALUE_FLOOR)
        return {
            "coefficient": coefficient,
            "coefficient_bps": coefficient * 10000.0,
            "standard_error": float(model.bse["feature_value"]),
            "t_stat": float(model.tvalues["feature_value"]),
            "p_value": p_value,
            "neg_log10_p_value": float(-np.log10(p_value)),
            "confidence_interval_lower": float(interval.iloc[0]),
            "confidence_interval_upper": float(interval.iloc[1]),
            "covariance_method": "TWO_WAY_CLUSTER_TICKER_SIGNAL_MONTH",
            "model_status": "OK",
        }
    except (ValueError, np.linalg.LinAlgError, ZeroDivisionError):
        return {
            "coefficient": np.nan, "coefficient_bps": np.nan, "standard_error": np.nan, "t_stat": np.nan,
            "p_value": np.nan, "neg_log10_p_value": np.nan, "confidence_interval_lower": np.nan,
            "confidence_interval_upper": np.nan,
            "covariance_method": "TWO_WAY_CLUSTER_TICKER_SIGNAL_MONTH_FAILED",
            "model_status": "CLUSTER_INFERENCE_FAILED",
        }


def primary_relationships(
    panel: pd.DataFrame,
    *,
    min_n: int = 50,
    min_unique_tickers: int = 20,
    min_unique_signal_months: int = 24,
    confidence_level: float = 0.95,
    fdr_alpha: float = 0.05,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    rows: list[dict[str, Any]] = []
    for feature in FEATURES:
        for horizon in HORIZONS:
            sample = panel.loc[
                panel["feature"].eq(feature) & panel["horizon_days"].eq(horizon)
            ].dropna(subset=["research_feature_value", "forward_return"]).copy()
            n = len(sample)
            tickers = sample["ticker"].nunique()
            months = pd.to_datetime(sample["signal_date"]).dt.to_period("M").nunique()
            thresholds_met = n >= min_n and tickers >= min_unique_tickers and months >= min_unique_signal_months
            base = {
                "feature": feature, "horizon_days": horizon, "n": n,
                "unique_tickers": tickers, "unique_signal_months": months,
                "pearson_correlation": sample["research_feature_value"].corr(sample["forward_return"], method="pearson") if n >= 2 else np.nan,
                "spearman_correlation": sample["research_feature_value"].corr(sample["forward_return"], method="spearman") if n >= 2 else np.nan,
            }
            if n >= 3 and tickers >= 2 and months >= 2 and sample["research_feature_value"].nunique() >= 2:
                fit = _clustered_fit(sample, confidence_level)
            else:
                fit = {
                    "coefficient": np.nan, "coefficient_bps": np.nan, "standard_error": np.nan, "t_stat": np.nan,
                    "p_value": np.nan, "neg_log10_p_value": np.nan, "confidence_interval_lower": np.nan,
                    "confidence_interval_upper": np.nan,
                    "covariance_method": "TWO_WAY_CLUSTER_NOT_ESTIMABLE",
                    "model_status": "LOW_SAMPLE",
                }
            reliable = bool(thresholds_met and fit["model_status"] == "OK")
            rows.append({
                **base, **fit,
                "reliable_sample": reliable,
                "sample_status": "OK" if reliable else "LOW_SAMPLE",
                "association_type": "DESCRIPTIVE_PREDICTIVE_RELATIONSHIP_NOT_CAUSAL",
            })
    relationships = pd.DataFrame(rows)
    relationships["q_value"] = np.maximum(benjamini_hochberg(relationships["p_value"]), P_VALUE_FLOOR)
    relationships["fdr_significant"] = relationships["reliable_sample"] & relationships["q_value"].le(fdr_alpha)
    fdr = relationships[[
        "feature", "horizon_days", "n", "unique_tickers", "unique_signal_months",
        "p_value", "neg_log10_p_value", "q_value", "reliable_sample", "fdr_significant",
    ]].copy()
    fdr.insert(0, "test_family", "ALL_ELIGIBLE_SEC_FEATURE_X_HORIZON_PRIMARY_TESTS")
    return relationships, fdr


def _expected_shortfall_10(values: pd.Series) -> float:
    sample = pd.to_numeric(values, errors="coerce").dropna()
    if sample.empty:
        return np.nan
    cutoff = sample.quantile(0.10)
    return float(sample.loc[sample <= cutoff].mean())


def quintile_diagnostics(panel: pd.DataFrame, *, minimum_n: int = 25) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    for (feature, horizon), raw in panel.groupby(["feature", "horizon_days"], sort=True):
        sample = raw.dropna(subset=["research_feature_value", "forward_return"]).copy()
        status = "OK"
        if len(sample) < minimum_n or sample["research_feature_value"].nunique() < 5:
            status = "INSUFFICIENT_VARIATION"
            rows.append({
                "feature": feature, "horizon_days": int(horizon), "quintile": "UNAVAILABLE",
                "n": len(sample), "mean_return": np.nan, "median_return": np.nan,
                "positive_rate": np.nan, "volatility": np.nan, "p10": np.nan,
                "p90": np.nan, "expected_shortfall_10": np.nan,
                "q5_minus_q1_mean_return": np.nan, "q5_minus_q1_median_return": np.nan,
                "q5_minus_q1_positive_rate": np.nan, "status": status,
            })
            continue
        try:
            sample["quintile"] = pd.qcut(sample["research_feature_value"], 5, labels=["Q1", "Q2", "Q3", "Q4", "Q5"], duplicates="drop")
        except ValueError:
            sample["quintile"] = np.nan
        if sample["quintile"].nunique() != 5:
            rows.append({
                "feature": feature, "horizon_days": int(horizon), "quintile": "UNAVAILABLE",
                "n": len(sample), "mean_return": np.nan, "median_return": np.nan,
                "positive_rate": np.nan, "volatility": np.nan, "p10": np.nan,
                "p90": np.nan, "expected_shortfall_10": np.nan,
                "q5_minus_q1_mean_return": np.nan, "q5_minus_q1_median_return": np.nan,
                "q5_minus_q1_positive_rate": np.nan, "status": "INSUFFICIENT_VARIATION",
            })
            continue
        summaries: dict[str, dict[str, float]] = {}
        for quintile, group in sample.groupby("quintile", observed=True, sort=True):
            values = group["forward_return"].astype(float)
            summaries[str(quintile)] = {
                "mean_return": float(values.mean()), "median_return": float(values.median()),
                "positive_rate": float(values.gt(0).mean()),
            }
            rows.append({
                "feature": feature, "horizon_days": int(horizon), "quintile": str(quintile),
                "n": len(values), **summaries[str(quintile)],
                "volatility": float(values.std(ddof=1)) if len(values) > 1 else np.nan,
                "p10": float(values.quantile(0.10)), "p90": float(values.quantile(0.90)),
                "expected_shortfall_10": _expected_shortfall_10(values),
                "q5_minus_q1_mean_return": np.nan, "q5_minus_q1_median_return": np.nan,
                "q5_minus_q1_positive_rate": np.nan, "status": status,
            })
        rows.append({
            "feature": feature, "horizon_days": int(horizon), "quintile": "Q5_MINUS_Q1",
            "n": len(sample), "mean_return": np.nan, "median_return": np.nan,
            "positive_rate": np.nan, "volatility": np.nan, "p10": np.nan, "p90": np.nan,
            "expected_shortfall_10": np.nan,
            "q5_minus_q1_mean_return": summaries["Q5"]["mean_return"] - summaries["Q1"]["mean_return"],
            "q5_minus_q1_median_return": summaries["Q5"]["median_return"] - summaries["Q1"]["median_return"],
            "q5_minus_q1_positive_rate": summaries["Q5"]["positive_rate"] - summaries["Q1"]["positive_rate"],
            "status": "DESCRIPTIVE_ONLY",
        })
    return pd.DataFrame(rows)


def _simple_coefficient(sample: pd.DataFrame) -> float:
    valid = sample.dropna(subset=["research_feature_value", "forward_return"])
    if len(valid) < 3 or valid["research_feature_value"].nunique() < 2:
        return np.nan
    design = sm.add_constant(valid["research_feature_value"].astype(float), has_constant="add")
    return float(sm.OLS(valid["forward_return"].astype(float), design).fit().params["research_feature_value"])


def event_day_sensitivity(panel: pd.DataFrame) -> pd.DataFrame:
    valid = panel.dropna(subset=["research_feature_value", "forward_return"]).copy()
    if valid.empty:
        return pd.DataFrame(columns=["analysis", "feature", "horizon_days", "n_event_days", "coefficient", "pearson_correlation", "weighting", "historical_index_membership_claim"])
    collapsed = valid.groupby(["feature", "horizon_days", "signal_date"], as_index=False).agg(
        research_feature_value=("research_feature_value", "median"),
        forward_return=("forward_return", "first"),
    )
    rows = []
    for (feature, horizon), group in collapsed.groupby(["feature", "horizon_days"], sort=True):
        rows.append({
            "analysis": "EVENT_DAY_COLLAPSED_SENSITIVITY", "feature": feature,
            "horizon_days": int(horizon), "n_event_days": len(group),
            "coefficient": _simple_coefficient(group),
            "pearson_correlation": group["research_feature_value"].corr(group["forward_return"]) if len(group) >= 2 else np.nan,
            "weighting": "UNWEIGHTED_EVENT_DAY_MEDIAN", "historical_index_membership_claim": False,
        })
    return pd.DataFrame(rows)


def add_event_day_sign_agreement(
    relationships: pd.DataFrame,
    sensitivity: pd.DataFrame,
) -> pd.DataFrame:
    result = relationships.copy()
    result["event_day_coefficient"] = np.nan
    result["event_day_sign_agreement"] = pd.NA
    if sensitivity.empty:
        return result
    lookup = sensitivity.set_index(["feature", "horizon_days"])["coefficient"]
    for index, row in result.loc[result["horizon_days"].isin(PRIMARY_HORIZONS)].iterrows():
        key = (row["feature"], int(row["horizon_days"]))
        if key not in lookup.index:
            continue
        event_day_coefficient = float(lookup.loc[key])
        result.at[index, "event_day_coefficient"] = event_day_coefficient
        if np.isfinite(row["coefficient"]) and np.isfinite(event_day_coefficient):
            result.at[index, "event_day_sign_agreement"] = bool(np.sign(row["coefficient"]) == np.sign(event_day_coefficient))
    return result


def roll_sensitivity(
    panel: pd.DataFrame,
    *,
    horizons: Iterable[int] = PRIMARY_HORIZONS,
    material_change: float = 0.005,
) -> pd.DataFrame:
    selected = panel.loc[panel["horizon_days"].isin(list(horizons))]
    masks = {
        "ALL": pd.Series(True, index=selected.index),
        "EXCLUDE_RETURN_SUSPECTS": ~selected["return_roll_suspect"].astype(bool),
        "EXCLUDE_RETURN_OR_VOLUME_SUSPECTS": ~(selected["return_roll_suspect"].astype(bool) | selected["volume_roll_suspect"].astype(bool)),
    }
    rows = []
    for (feature, horizon), group in selected.groupby(["feature", "horizon_days"], sort=True):
        all_coefficient = _simple_coefficient(group)
        for sample_name, mask in masks.items():
            sample = group.loc[mask.reindex(group.index, fill_value=False)]
            coefficient = _simple_coefficient(sample)
            changed_sign = bool(np.isfinite(all_coefficient) and np.isfinite(coefficient) and np.sign(all_coefficient) != np.sign(coefficient))
            magnitude_change = coefficient - all_coefficient if np.isfinite(coefficient) and np.isfinite(all_coefficient) else np.nan
            rows.append({
                "feature": feature, "horizon_days": int(horizon), "sample": sample_name,
                "n": int(sample.dropna(subset=["research_feature_value", "forward_return"]).shape[0]),
                "coefficient": coefficient, "all_coefficient": all_coefficient,
                "coefficient_change_vs_all": magnitude_change, "sign_changed": changed_sign,
                "material_change": bool(changed_sign or (np.isfinite(magnitude_change) and abs(magnitude_change) >= material_change)) if sample_name != "ALL" else False,
                "suspect_dates_are_confirmed_rolls": False,
            })
    return pd.DataFrame(rows)


def rolling_stability(
    panel: pd.DataFrame,
    *,
    research_start: date,
    research_end: date,
    window_months: int = 60,
    step_months: int = 12,
    minimum_n: int = 30,
    minimum_valid_windows: int = 3,
    stable_direction_threshold: float = 0.75,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    starts = pd.date_range(pd.Timestamp(research_start), pd.Timestamp(research_end), freq=pd.DateOffset(months=step_months))
    rows: list[dict[str, Any]] = []
    for start in starts:
        end = min(start + pd.DateOffset(months=window_months) - pd.offsets.Day(1), pd.Timestamp(research_end))
        if end - start < pd.offsets.Day(365 * 4):
            continue
        window = panel.loc[pd.to_datetime(panel["signal_date"]).between(start, end)]
        for feature in FEATURES:
            for horizon in PRIMARY_HORIZONS:
                sample = window.loc[window["feature"].eq(feature) & window["horizon_days"].eq(horizon)].dropna(subset=["research_feature_value", "forward_return"])
                coefficient = _simple_coefficient(sample) if len(sample) >= minimum_n else np.nan
                rows.append({
                    "window_start": start, "window_end": end, "feature": feature,
                    "horizon_days": horizon, "n": len(sample), "unique_tickers": sample["ticker"].nunique(),
                    "coefficient": coefficient,
                    "correlation": sample["research_feature_value"].corr(sample["forward_return"]) if len(sample) >= minimum_n else np.nan,
                    "sign": int(np.sign(coefficient)) if np.isfinite(coefficient) else 0,
                    "sample_status": "OK" if len(sample) >= minimum_n else "LOW_SAMPLE",
                })
    windows = pd.DataFrame(rows)
    summaries = []
    if not windows.empty:
        full_coefficients = {
            (feature, horizon): _simple_coefficient(panel.loc[panel["feature"].eq(feature) & panel["horizon_days"].eq(horizon)])
            for feature in FEATURES for horizon in PRIMARY_HORIZONS
        }
        for (feature, horizon), group in windows.groupby(["feature", "horizon_days"], sort=True):
            valid = group.loc[group["sample_status"].eq("OK") & group["coefficient"].notna()]
            positive = int(valid["coefficient"].gt(0).sum())
            negative = int(valid["coefficient"].lt(0).sum())
            consistency = max(positive, negative) / len(valid) if len(valid) else np.nan
            full = full_coefficients[(feature, int(horizon))]
            summaries.append({
                "feature": feature, "horizon_days": int(horizon), "valid_window_count": len(valid),
                "positive_window_count": positive, "negative_window_count": negative,
                "sign_consistency_rate": consistency, "full_sample_sign": int(np.sign(full)) if np.isfinite(full) else 0,
                "stable_direction": bool(len(valid) >= minimum_valid_windows and np.isfinite(consistency) and consistency >= stable_direction_threshold),
            })
    return windows, pd.DataFrame(summaries)


def feature_coverage(events: pd.DataFrame, panel: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for feature in FEATURES:
        feature_events = events.loc[events["feature"].eq(feature)]
        valid = panel.loc[panel["feature"].eq(feature) & panel["outcome_valid"].astype(bool) & panel["research_feature_value"].notna()]
        rows.append({
            "feature": feature, "event_count": len(feature_events),
            "normalized_event_count": int(feature_events["research_feature_value"].notna().sum()) if not feature_events.empty else 0,
            "unique_tickers": feature_events["ticker"].nunique(),
            "valid_outcome_count": len(valid),
            "first_signal_date": feature_events["signal_date"].min() if not feature_events.empty else pd.NaT,
            "last_signal_date": feature_events["signal_date"].max() if not feature_events.empty else pd.NaT,
            "cohort_definition": COHORT, "survivorship_status": SURVIVORSHIP_STATUS,
        })
    return pd.DataFrame(rows)


def feature_value_diagnostics(events: pd.DataFrame) -> pd.DataFrame:
    """Full-sample tail diagnostics only; never used to transform historical values."""

    rows = []
    for feature in FEATURES:
        values = pd.to_numeric(events.loc[events["feature"].eq(feature), "raw_feature_value"], errors="coerce").dropna()
        rows.append({
            "feature": feature, "n": len(values),
            "median": float(values.median()) if not values.empty else np.nan,
            "p01": float(values.quantile(0.01)) if not values.empty else np.nan,
            "p05": float(values.quantile(0.05)) if not values.empty else np.nan,
            "p95": float(values.quantile(0.95)) if not values.empty else np.nan,
            "p99": float(values.quantile(0.99)) if not values.empty else np.nan,
            "min": float(values.min()) if not values.empty else np.nan,
            "max": float(values.max()) if not values.empty else np.nan,
            "diagnostic_only": True,
        })
    return pd.DataFrame(rows)


def _empty_analysis_frames() -> dict[str, pd.DataFrame]:
    return {
        "fundamental_event_panel.csv": pd.DataFrame(columns=OUTCOME_COLUMNS),
        "fundamental_event_exclusions.csv": pd.DataFrame(columns=EXCLUSION_COLUMNS),
        "fundamental_revision_audit.csv": pd.DataFrame(columns=REVISION_COLUMNS),
        "feature_value_diagnostics.csv": pd.DataFrame(columns=[
            "feature", "n", "median", "p01", "p05", "p95", "p99", "min", "max",
            "diagnostic_only",
        ]),
        "feature_coverage_summary.csv": pd.DataFrame(columns=[
            "feature", "event_count", "normalized_event_count", "unique_tickers",
            "valid_outcome_count", "first_signal_date", "last_signal_date",
            "cohort_definition", "survivorship_status",
        ]),
        "feature_relationship_summary.csv": pd.DataFrame(columns=[
            "feature", "horizon_days", "n", "unique_tickers", "unique_signal_months",
            "pearson_correlation", "spearman_correlation", "coefficient", "coefficient_bps",
            "standard_error", "t_stat", "p_value", "neg_log10_p_value",
            "confidence_interval_lower", "confidence_interval_upper",
            "covariance_method", "model_status", "reliable_sample", "sample_status",
            "association_type", "q_value", "fdr_significant", "event_day_coefficient",
            "event_day_sign_agreement",
        ]),
        "feature_fdr_summary.csv": pd.DataFrame(columns=[
            "test_family", "feature", "horizon_days", "n", "unique_tickers",
            "unique_signal_months", "p_value", "neg_log10_p_value", "q_value",
            "reliable_sample", "fdr_significant",
        ]),
        "feature_quintile_summary.csv": pd.DataFrame(columns=[
            "feature", "horizon_days", "quintile", "n", "mean_return", "median_return",
            "positive_rate", "volatility", "p10", "p90", "expected_shortfall_10",
            "q5_minus_q1_mean_return", "q5_minus_q1_median_return",
            "q5_minus_q1_positive_rate", "status",
        ]),
        "feature_event_day_sensitivity.csv": pd.DataFrame(columns=[
            "analysis", "feature", "horizon_days", "n_event_days", "coefficient",
            "pearson_correlation", "weighting", "historical_index_membership_claim",
        ]),
        "feature_roll_sensitivity.csv": pd.DataFrame(columns=[
            "feature", "horizon_days", "sample", "n", "coefficient", "all_coefficient",
            "coefficient_change_vs_all", "sign_changed", "material_change",
            "suspect_dates_are_confirmed_rolls",
        ]),
        "feature_rolling_stability.csv": pd.DataFrame(columns=[
            "window_start", "window_end", "feature", "horizon_days", "n",
            "unique_tickers", "coefficient", "correlation", "sign", "sample_status",
        ]),
        "feature_stability_summary.csv": pd.DataFrame(columns=[
            "feature", "horizon_days", "valid_window_count", "positive_window_count",
            "negative_window_count", "sign_consistency_rate", "full_sample_sign",
            "stable_direction",
        ]),
    }


def _sha256(path: Path) -> str:
    digest = sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _git(*args: str) -> str:
    try:
        return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()
    except Exception:
        return "unknown"


def _relative(path: Path) -> str:
    return str(path.resolve().relative_to(ROOT)) if path.resolve().is_relative_to(ROOT) else str(path)


def _render_report(handoff: Mapping[str, Any]) -> str:
    empirical = bool(handoff["real_empirical_results_generated"])
    finding = (
        f"Reliable FDR-significant relationships: {handoff['fdr_significant_count']} of "
        f"{handoff['reliable_test_count']} reliable tests."
        if empirical
        else "No empirical relationship results were generated in this runtime because the populated local SEC input is unavailable."
    )
    return "\n".join([
        "# NQ Part 2 — Fundamental × NQ Relationship Research",
        "",
        "## 1. Objective",
        "",
        "Evaluate descriptive/predictive associations between PIT-safe company filing features and subsequent NQ returns. This is not a causal or trading study.",
        "",
        "## 2. Current-proxy-cohort limitation",
        "",
        "The population is `CURRENT_PROXY_COHORT`. It is not historical NDX membership. QQQ weights are never applied backward; survivorship status is `DEFERRED_SURVIVORSHIP_RISK`.",
        "",
        "## 3. SEC PIT methodology",
        "",
        "`accepted_at` controls availability when present; `filing_date` is the fallback. `period_end` never controls information availability. Each economic identity keeps only its first-known observation. Later identical disclosures and later revisions/restatements are excluded from primary events and retained in `fundamental_revision_audit.csv`.",
        "",
        "## 4. Feature construction",
        "",
        "Nine verified SEC features use comparable fiscal periods. Pooled inference uses prior-only within-ticker robust z-scores: median center, 1.4826×MAD scale, IQR/1.349 fallback, a numerical relative floor, and a fixed ±10 inference cap. Center, scale, method, unclipped value, and clipping status are recorded. Full-sample tail summaries are diagnostic only.",
        "",
        "## 5. Conservative signal timing",
        "",
        "The entry reference is the first available NQ trading close strictly after the filing information date.",
        "",
        "## 6. NQ price-source limitation",
        "",
        "Yahoo `NQ=F` is `CONTINUOUS_AUXILIARY`, valid for relationship research but not exact futures P&L, roll cost, settlement, expiry, slippage, or execution claims.",
        "",
        "## 7. Sample and 2026 exclusion",
        "",
        f"Research sample: {handoff['research_start']} through {handoff['research_end']}; 2026 outcomes included: `{str(handoff['2026_outcomes_included']).lower()}`.",
        "",
        "## 8. Statistical framework",
        "",
        "Primary inference is univariate OLS with two-way clustered covariance by ticker and signal calendar month. IID standard errors are never substituted. Numerical p-values are floored at machine tiny and reported with `neg_log10_p_value`; coefficients are also reported in basis points.",
        "",
        "## 9. FDR results",
        "",
        f"{finding} BH-FDR is applied once across the nine-feature × five-horizon family (maximum 45 tests).",
        "",
        "## 10. Quintile diagnostics",
        "",
        "Quintiles are descriptive and safely report insufficient variation when duplicate edges prevent five bins.",
        "",
        "## 11. Same-date sensitivity",
        "",
        "Company signals are collapsed to an unweighted event-day median. This is not an index aggregate. Primary 5D/10D rows report whether event-day and company-event coefficient signs agree.",
        "",
        "## 12. Roll sensitivity",
        "",
        "Primary 5D/10D results compare all observations with two suspect-date exclusions. Suspect dates are not asserted to be confirmed rolls.",
        "",
        "## 13. Time stability",
        "",
        "Rolling 60-month windows advance in 12-month steps and require sufficient samples and at least three valid windows before stable direction can be reported.",
        "",
        "## 14. Alpha Vantage limitation",
        "",
        f"Alpha enrichment status: `{handoff['alpha_enrichment_status']}`. This pass makes no Alpha network calls and excludes current-only estimates from historical inference.",
        "",
        "## 15. Findings",
        "",
        finding,
        "",
        "## 16. What Part 2 does not establish",
        "",
        "No causality, historical NDX aggregate, exact futures P&L, score, optimized weights, directional recommendation, or trading rule is established. `shares_outstanding_growth` remains in the 45-test family but is explicitly split-sensitive and must not be interpreted as pure dilution.",
        "",
        "## 17. Handoff to Part 3 / Part 5",
        "",
        f"Previous Pass 2 results invalidated for data integrity: `{str(handoff['previous_result_invalidated_due_to_data_integrity']).lower()}`. Ready for Part 3: `{str(handoff['ready_for_part3']).lower()}`. Ready for later Part 5 evidence integration: `{str(handoff['ready_for_part5_integration']).lower()}`. Statistical significance is not a completion requirement.",
        "",
    ])


def run_part2_pass2(
    *,
    config_path: Path = DEFAULT_CONFIG,
    timestamp: str | None = None,
) -> dict[str, Any]:
    config = load_config(config_path)
    now = timestamp or utc_now()
    research_start = date.fromisoformat(str(config["research_sample"]["start"]))
    research_end = date.fromisoformat(str(config["research_sample"]["end"]))
    output_dir = ROOT / config["outputs"]["directory"]
    report_path = ROOT / config["outputs"]["report"]
    output_dir.mkdir(parents=True, exist_ok=True)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    input_paths = {name: ROOT / value for name, value in config["inputs"].items()}
    missing_inputs = [name for name, path in input_paths.items() if not path.exists()]
    if missing_inputs:
        raise Part2Pass2Error(f"missing required inputs: {missing_inputs}")

    fundamentals = pd.read_csv(input_paths["fundamentals"], encoding="utf-8-sig")
    universe = pd.read_csv(input_paths["current_universe"], encoding="utf-8-sig")
    pass1_handoff = json.loads(input_paths["pass1_handoff"].read_text(encoding="utf-8"))
    frames = _empty_analysis_frames()
    canonicalization_stats = {
        "raw_economic_observation_count": 0,
        "canonical_economic_observation_count": 0,
        "repeated_disclosure_count": 0,
        "revision_restatement_count": 0,
        "canonical_primary_feature_event_count": 0,
    }
    empirical = False
    status = "LOCAL_DATA_REQUIRED"
    if not fundamentals.empty and not universe.empty:
        governed = set(universe["ticker"].astype(str))
        fundamentals = fundamentals.loc[fundamentals["ticker"].astype(str).isin(governed)].copy()
        events, exclusions, revision_audit, canonicalization_stats = build_fundamental_events(
            fundamentals,
            research_start=research_start,
            research_end=research_end,
            minimum_prior_history=int(config["feature_engineering"]["minimum_prior_history"]),
            comparable_duration_tolerance_days=int(config["feature_engineering"]["comparable_duration_tolerance_days"]),
            near_zero_denominator=float(config["feature_engineering"]["near_zero_denominator"]),
            extreme_margin_absolute=float(config["feature_engineering"]["extreme_margin_absolute"]),
            robust_scale_relative_floor=float(config["feature_engineering"]["robust_scale_relative_floor"]),
            normalization_clip_limit=float(config["feature_engineering"]["normalization_clip_limit"]),
        )
        prices = pd.read_csv(input_paths["prices"], encoding="utf-8-sig")
        panel = attach_forward_returns(
            events, prices, research_end=research_end,
            return_suspects=load_suspect_dates(input_paths["return_roll_suspects"]),
            volume_suspects=load_suspect_dates(input_paths["volume_roll_suspects"]),
        )
        relationships, fdr = primary_relationships(
            panel,
            min_n=int(config["inference"]["min_n"]),
            min_unique_tickers=int(config["inference"]["min_unique_tickers"]),
            min_unique_signal_months=int(config["inference"]["min_unique_signal_months"]),
            confidence_level=float(config["inference"]["confidence_level"]),
            fdr_alpha=float(config["inference"]["fdr_alpha"]),
        )
        event_day = event_day_sensitivity(panel)
        relationships = add_event_day_sign_agreement(relationships, event_day)
        windows, stability = rolling_stability(
            panel, research_start=research_start, research_end=research_end,
            window_months=int(config["time_stability"]["window_months"]),
            step_months=int(config["time_stability"]["step_months"]),
            minimum_n=int(config["time_stability"]["minimum_n"]),
            minimum_valid_windows=int(config["time_stability"]["minimum_valid_windows"]),
            stable_direction_threshold=float(config["time_stability"]["stable_direction_threshold"]),
        )
        frames = {
            "fundamental_event_panel.csv": panel,
            "fundamental_event_exclusions.csv": exclusions,
            "fundamental_revision_audit.csv": revision_audit,
            "feature_value_diagnostics.csv": feature_value_diagnostics(events),
            "feature_coverage_summary.csv": feature_coverage(events, panel),
            "feature_relationship_summary.csv": relationships,
            "feature_fdr_summary.csv": fdr,
            "feature_quintile_summary.csv": quintile_diagnostics(panel, minimum_n=int(config["quintiles"]["minimum_n"])),
            "feature_event_day_sensitivity.csv": event_day,
            "feature_roll_sensitivity.csv": roll_sensitivity(panel, material_change=float(config["roll_sensitivity"]["material_coefficient_change"])),
            "feature_rolling_stability.csv": windows,
            "feature_stability_summary.csv": stability,
        }
        empirical = bool(panel["forward_return"].notna().any())
        status = "COMPLETE" if empirical else "INSUFFICIENT_VALID_OUTCOMES"

    for filename, frame in frames.items():
        atomic_csv(frame, output_dir / filename)
    relationships = frames["feature_relationship_summary.csv"]
    coverage = frames["feature_coverage_summary.csv"]
    panel = frames["fundamental_event_panel.csv"]
    reliable = relationships.loc[relationships["reliable_sample"].astype(bool)] if not relationships.empty else relationships
    significant = reliable.loc[reliable["fdr_significant"].astype(bool)] if not reliable.empty else reliable
    research_complete = bool(empirical and len(reliable) > 0)
    if empirical:
        status = "COMPLETE" if research_complete else "COMPLETE_LOW_SAMPLE"
    usable_features = coverage.loc[coverage["normalized_event_count"].gt(0), "feature"].tolist() if not coverage.empty else []
    inferential = reliable["feature"].drop_duplicates().tolist() if not reliable.empty else []
    low_sample = relationships.loc[~relationships["reliable_sample"].astype(bool), ["feature", "horizon_days", "n"]].to_dict("records") if not relationships.empty else []
    roll_frame = frames["feature_roll_sensitivity.csv"]
    stability_frame = frames["feature_stability_summary.csv"]
    exclusions_frame = frames["fundamental_event_exclusions.csv"]
    raw_observations = int(canonicalization_stats["raw_economic_observation_count"])
    canonical_observations = int(canonicalization_stats["canonical_economic_observation_count"])
    clipped_event_count = int(panel.loc[panel["normalization_clipped"].astype(bool), "event_id"].nunique()) if not panel.empty else 0
    insufficient_variation_count = int(exclusions_frame["reason"].eq("INSUFFICIENT_ROBUST_VARIATION").sum()) if not exclusions_frame.empty else 0
    sign_disagreements = relationships.loc[
        relationships["horizon_days"].isin(PRIMARY_HORIZONS)
        & relationships["event_day_sign_agreement"].eq(False),
        ["feature", "horizon_days"],
    ].to_dict("records") if not relationships.empty else []
    handoff = {
        "part": 2, "pass": 2, "status": status, "as_of": now,
        "research_start": research_start.isoformat(), "research_end": research_end.isoformat(),
        "oos_start": str(config["research_sample"]["oos_start"]),
        "cohort_definition": COHORT,
        "current_universe_source": pass1_handoff.get("current_universe_source", "UNAVAILABLE"),
        "current_universe_status": pass1_handoff.get("current_universe_status", "UNAVAILABLE"),
        "historical_membership_status": SURVIVORSHIP_STATUS,
        "historical_ndx_aggregate_performed": False,
        "price_source": config["price_source"]["name"],
        "price_source_role": config["price_source"]["role"],
        "valid_for_exact_futures_pnl": False,
        "usable_features": usable_features,
        "primary_inferential_features": inferential,
        "descriptive_only_features": sorted(set(usable_features) - set(inferential)),
        "raw_primary_event_count": raw_observations,
        "canonical_primary_event_count": canonical_observations,
        "repeated_disclosure_count": int(canonicalization_stats["repeated_disclosure_count"]),
        "revision_restatement_count": int(canonicalization_stats["revision_restatement_count"]),
        "event_canonicalization_ratio": canonical_observations / raw_observations if raw_observations else None,
        "normalization_method": NORMALIZATION_METHOD,
        "normalization_clip_limit": float(config["feature_engineering"]["normalization_clip_limit"]),
        "normalization_clipped_event_count": clipped_event_count,
        "insufficient_robust_variation_count": insufficient_variation_count,
        "feature_quality_warnings": [
            "shares_outstanding_growth is SPLIT_SENSITIVE_SHARE_COUNT and must not be interpreted as pure dilution."
        ],
        "event_count": int(panel["event_id"].nunique()) if not panel.empty else 0,
        "valid_event_count": int(panel.loc[panel["forward_return"].notna(), "event_id"].nunique()) if not panel.empty else 0,
        "unique_ticker_count": int(panel["ticker"].nunique()) if not panel.empty else 0,
        "coverage_by_feature": coverage.set_index("feature")["normalized_event_count"].to_dict() if not coverage.empty else {},
        "horizons": list(HORIZONS), "primary_horizons": list(PRIMARY_HORIZONS),
        "primary_test_count": len(relationships), "reliable_test_count": len(reliable),
        "fdr_significant_count": len(significant),
        "fdr_significant_relationships": significant[["feature", "horizon_days", "coefficient", "q_value"]].to_dict("records") if not significant.empty else [],
        "low_sample_relationships": low_sample,
        "roll_sensitivity_warnings": roll_frame.loc[roll_frame["material_change"].astype(bool), ["feature", "horizon_days", "sample"]].to_dict("records") if not roll_frame.empty else [],
        "stability_warnings": stability_frame.loc[~stability_frame["stable_direction"].astype(bool), ["feature", "horizon_days", "valid_window_count"]].to_dict("records") if not stability_frame.empty else [],
        "data_quality_warnings": [
            "CURRENT_PROXY_COHORT is survivorship-biased and is not historical NDX membership.",
            *[f"Event-day coefficient sign disagrees for {item['feature']} at {item['horizon_days']}D." for item in sign_disagreements],
        ],
        "alpha_enrichment_status": config["alpha_enrichment_status"],
        "2026_outcomes_included": False,
        "trading_strategy_generated": False,
        "directional_recommendation_generated": False,
        "composite_fundamental_score_generated": False,
        "ready_for_part3": research_complete,
        "ready_for_part5_integration": research_complete,
        "real_empirical_results_generated": empirical,
        "local_rerun_required": not empirical,
        "previous_result_invalidated_due_to_data_integrity": True,
        "previous_result_invalidation_reason": "Earlier results used repeated/revised disclosures as pseudo-events and non-robust expanding mean/std normalization with pathological leverage.",
    }
    handoff_path = output_dir / "part2_pass2_handoff.json"
    atomic_json(handoff, handoff_path)
    report_path.write_text(_render_report(handoff), encoding="utf-8")
    output_paths = [output_dir / name for name in frames] + [handoff_path, report_path]
    manifest = {
        "part": 2, "pass": 2, "branch": _git("branch", "--show-current"),
        "git_commit": _git("rev-parse", "HEAD"), "run_timestamp": now,
        "config_hash": _sha256(config_path),
        "input_hashes": {_relative(path): _sha256(path) for path in input_paths.values()},
        "output_hashes": {_relative(path): _sha256(path) for path in output_paths},
        "python_version": platform.python_version(),
        "package_versions": {
            "pandas": importlib.metadata.version("pandas"),
            "numpy": importlib.metadata.version("numpy"),
            "statsmodels": importlib.metadata.version("statsmodels"),
            "PyYAML": importlib.metadata.version("PyYAML"),
        },
        "price_source": config["price_source"],
        "research_dates": config["research_sample"],
        "feature_list": list(FEATURES), "horizons": list(HORIZONS),
        "fdr_family": config["inference"]["family"],
        "covariance_method": "TWO_WAY_CLUSTER_TICKER_SIGNAL_MONTH",
        "cohort_definition": COHORT, "survivorship_limitation": SURVIVORSHIP_STATUS,
        "event_canonicalization_policy": "FIRST_KNOWN_ECONOMIC_OBSERVATION",
        "normalization_method": NORMALIZATION_METHOD,
        "normalization_clip_limit": float(config["feature_engineering"]["normalization_clip_limit"]),
        "robust_scale_relative_floor": float(config["feature_engineering"]["robust_scale_relative_floor"]),
        "p_value_floor": P_VALUE_FLOOR,
        "random_seeds": {}, "alpha_network_calls_performed": False,
        "real_empirical_results_generated": empirical,
    }
    manifest_path = output_dir / "part2_pass2_manifest.json"
    atomic_json(manifest, manifest_path)
    return {"handoff": handoff, "manifest": manifest, "frames": frames, "report_path": report_path, "manifest_path": manifest_path}
