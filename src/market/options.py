"""Provider-neutral futures-options schemas, quality controls, and features."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Mapping

import numpy as np
import pandas as pd


OPTIONS_SCHEMA_VERSION = "1.0"
RAW_CHAIN_FIELDS = (
    "schema_version", "asset", "underlying_symbol", "underlying_contract",
    "underlying_price", "option_symbol", "option_expiry", "days_to_expiry",
    "option_type", "strike", "event_time", "received_at", "bid", "ask",
    "last", "settlement", "volume", "open_interest", "open_interest_change",
    "implied_volatility", "delta", "gamma", "vega", "theta", "rho",
    "provider", "source_role", "source_tier", "is_realtime",
    "declared_delay_seconds", "observed_delay_seconds", "freshness_status",
    "entitlement_status", "data_quality_status",
)
OBSERVED_FIELDS = (
    "strike", "option_expiry", "volume", "open_interest", "bid", "ask", "last",
    "settlement", "implied_volatility", "delta", "gamma", "vega", "theta", "rho",
)
DERIVED_FEATURES = (
    "put_call_volume_ratio", "put_call_oi_ratio", "atm_iv", "atm_iv_change",
    "iv_term_slope", "skew_25d", "skew_change", "implied_expected_move",
    "call_oi_concentration_near_price", "put_oi_concentration_near_price",
    "nearest_major_call_oi_distance", "nearest_major_put_oi_distance",
    "expiry_oi_concentration",
)
ASSUMPTION_DEPENDENT_FEATURES = (
    "dealer_gamma_exposure", "dealer_positioning", "gamma_flip", "max_pain",
)
QUALITY_STATUSES = (
    "OK", "STALE", "ILLIQUID", "ZERO_BID", "WIDE_SPREAD", "MISSING_IV",
    "MISSING_OI", "MISSING_GREEKS", "LICENSE_REQUIRED", "ENTITLEMENT_UNKNOWN",
)
ETF_INDEX_SUBSTITUTES = {
    "NQ": {"QQQ", "NDX"}, "GC": {"GLD"}, "SI": {"SLV"},
    "CL": {"USO"}, "NG": {"UNG"},
}


def multi_asset_options_registry() -> pd.DataFrame:
    """Return the futures-options target registry; no ETF/index substitutes."""

    rows = [
        ("NQ", "NQ", "MNQ", "NQ/MNQ futures options", "CME", 20.0, 20.0),
        ("GC", "GC", "MGC", "GC/MGC futures options", "COMEX", 100.0, 100.0),
        ("SI", "SI", "SIL", "SI/SIL futures options", "COMEX", 5000.0, 5000.0),
        ("CL", "CL", "MCL", "CL/MCL futures options", "NYMEX", 1000.0, 1000.0),
        ("NG", "NG", "MNG", "NG/MNG futures options", "NYMEX", 10000.0, 10000.0),
    ]
    columns = ["asset", "standard_futures_symbol", "micro_futures_symbol", "options_family", "exchange", "standard_contract_multiplier_reference", "standard_options_multiplier_reference"]
    result = pd.DataFrame(rows, columns=columns)
    result["cqg_mapping"] = result["asset"].map(lambda asset: f"CONFIGURE_ENTITLED_CQG_{asset}_OPTIONS")
    result["cme_mapping"] = result["asset"].map(lambda asset: f"CONFIGURE_LICENSED_CME_{asset}_OPTIONS")
    result["status"] = "REGISTRY_READY_PROVIDER_ACCESS_PENDING"
    result["substitute_prohibited"] = result["asset"].map(lambda asset: ",".join(sorted(ETF_INDEX_SUBSTITUTES[asset])))
    return result


def empty_chain() -> pd.DataFrame:
    return pd.DataFrame(columns=RAW_CHAIN_FIELDS)


def validate_futures_option_identity(asset: str, underlying_symbol: str) -> None:
    """Reject ETF/index option substitutions for a futures-options asset."""

    if underlying_symbol.upper() in ETF_INDEX_SUBSTITUTES.get(asset.upper(), set()):
        raise ValueError(f"{underlying_symbol} options are not {asset} futures options")


def normalize_chain(chain: pd.DataFrame, *, wide_spread_ratio: float = 0.25) -> pd.DataFrame:
    """Normalize a chain without filling unavailable IV, OI, or Greeks."""

    result = chain.copy()
    for field in RAW_CHAIN_FIELDS:
        if field not in result:
            result[field] = np.nan
    result["schema_version"] = result["schema_version"].fillna(OPTIONS_SCHEMA_VERSION)
    for field in ("event_time", "received_at", "option_expiry"):
        result[field] = pd.to_datetime(result[field], errors="coerce", utc=True)
    numeric = (
        "underlying_price", "days_to_expiry", "strike", "bid", "ask", "last",
        "settlement", "volume", "open_interest", "open_interest_change",
        "implied_volatility", "delta", "gamma", "vega", "theta", "rho",
        "declared_delay_seconds", "observed_delay_seconds",
    )
    for field in numeric:
        result[field] = pd.to_numeric(result[field], errors="coerce")
    result["option_type"] = result["option_type"].astype("string").str.upper().replace({"CALL": "C", "PUT": "P"})
    if not result["option_type"].dropna().isin(["C", "P"]).all():
        raise ValueError("option_type must be C or P")
    for row in result.loc[:, ["asset", "underlying_symbol"]].dropna().drop_duplicates().itertuples(index=False):
        validate_futures_option_identity(str(row.asset), str(row.underlying_symbol))
    requested_realtime = result["is_realtime"].map(lambda value: value is True or str(value).lower() == "true")
    entitled = result["entitlement_status"].astype("string").str.upper().isin(["ENTITLED", "REALTIME_ENTITLED", "OK"])
    fresh = result["freshness_status"].astype("string").str.upper().isin(["FRESH", "REALTIME"])
    timing_evidence = result["event_time"].notna() & result["received_at"].notna() & result["observed_delay_seconds"].notna()
    no_declared_delay = result["declared_delay_seconds"].fillna(0).eq(0)
    result["is_realtime"] = requested_realtime & entitled & fresh & timing_evidence & no_declared_delay
    statuses = []
    for row in result.itertuples(index=False):
        flags: list[str] = []
        if str(row.freshness_status).upper() == "STALE":
            flags.append("STALE")
        if pd.notna(row.bid) and row.bid == 0:
            flags.append("ZERO_BID")
        midpoint = np.nan if pd.isna(row.bid) or pd.isna(row.ask) else (row.bid + row.ask) / 2
        if pd.notna(midpoint) and midpoint > 0 and (row.ask - row.bid) / midpoint > wide_spread_ratio:
            flags.append("WIDE_SPREAD")
        if (pd.isna(row.volume) or row.volume == 0) and (pd.isna(row.open_interest) or row.open_interest == 0):
            flags.append("ILLIQUID")
        if pd.isna(row.implied_volatility):
            flags.append("MISSING_IV")
        if pd.isna(row.open_interest):
            flags.append("MISSING_OI")
        if any(pd.isna(getattr(row, greek)) for greek in ("delta", "gamma", "vega", "theta", "rho")):
            flags.append("MISSING_GREEKS")
        entitlement = str(row.entitlement_status).upper()
        if entitlement in {"LICENSE_REQUIRED", "ENTITLEMENT_UNKNOWN"}:
            flags.append(entitlement)
        statuses.append(";".join(dict.fromkeys(flags)) if flags else "OK")
    result["data_quality_status"] = statuses
    return result.loc[:, RAW_CHAIN_FIELDS]


class OptionsProvider(ABC):
    """Provider interface for entitled futures-options chains."""

    name: str
    source_role: str

    @abstractmethod
    def status(self) -> Mapping[str, Any]: ...

    @abstractmethod
    def fetch_chain(self, asset: str, underlying_contract: str | None = None) -> pd.DataFrame: ...


@dataclass
class InterfaceOnlyOptionsProvider(OptionsProvider):
    name: str
    interface_status: str
    source_role: str = "PRODUCTION_PENDING_ENTITLEMENT"

    def status(self) -> Mapping[str, Any]:
        return {
            "provider": self.name,
            "status": self.interface_status,
            "usable": False,
            "limitation": "No configured and proven entitlement/license in this environment.",
        }

    def fetch_chain(self, asset: str, underlying_contract: str | None = None) -> pd.DataFrame:
        del asset, underlying_contract
        return empty_chain()


class CQGOptionsProvider(InterfaceOnlyOptionsProvider):
    def __init__(self) -> None:
        super().__init__("CQG", "INTERFACE_READY_PENDING_ENTITLEMENT")


class CMEOptionsProvider(InterfaceOnlyOptionsProvider):
    def __init__(self) -> None:
        super().__init__("CME_LICENSED", "INTERFACE_READY_PENDING_LICENSE")


class YahooFuturesOptionsProvider(InterfaceOnlyOptionsProvider):
    def __init__(self) -> None:
        super().__init__("YAHOO", "UNSUPPORTED", source_role="UNSUPPORTED_NOT_PRODUCTION")


def options_activity(chain: pd.DataFrame) -> dict[str, float | None]:
    frame = normalize_chain(chain)
    calls, puts = frame.loc[frame["option_type"].eq("C")], frame.loc[frame["option_type"].eq("P")]
    def total(group: pd.DataFrame, field: str) -> float | None:
        return float(group[field].sum(min_count=1)) if group[field].notna().any() else None
    call_volume, put_volume = total(calls, "volume"), total(puts, "volume")
    call_oi, put_oi = total(calls, "open_interest"), total(puts, "open_interest")
    def ratio(numerator: float | None, denominator: float | None) -> float | None:
        return numerator / denominator if numerator is not None and denominator not in (None, 0) else None
    return {
        "total_call_volume": call_volume, "total_put_volume": put_volume,
        "total_call_oi": call_oi, "total_put_oi": put_oi,
        "put_call_volume_ratio": ratio(put_volume, call_volume),
        "put_call_oi_ratio": ratio(put_oi, call_oi),
    }


def atm_option_rows(chain: pd.DataFrame, *, expiry: Any | None = None) -> pd.DataFrame:
    frame = normalize_chain(chain)
    frame = frame.loc[frame["implied_volatility"].notna() & frame["underlying_price"].notna()]
    if expiry is not None and not pd.isna(expiry):
        target = pd.Timestamp(expiry, tz="UTC") if pd.Timestamp(expiry).tzinfo is None else pd.Timestamp(expiry).tz_convert("UTC")
        frame = frame.loc[frame["option_expiry"].eq(target)]
    elif not frame.empty:
        expiries = frame.loc[frame["days_to_expiry"].ge(0)].sort_values("days_to_expiry")["option_expiry"]
        if not expiries.empty:
            frame = frame.loc[frame["option_expiry"].eq(expiries.iloc[0])]
    if frame.empty:
        return frame
    distance = (frame["strike"] - frame["underlying_price"]).abs()
    minimum = distance.min()
    return frame.loc[distance.eq(minimum)]


def atm_iv(chain: pd.DataFrame, *, expiry: Any | None = None) -> float | None:
    rows = atm_option_rows(chain, expiry=expiry)
    return float(rows["implied_volatility"].mean()) if not rows.empty else None


def skew_25_delta(chain: pd.DataFrame, *, expiry: Any | None = None) -> dict[str, float | None]:
    frame = normalize_chain(chain)
    frame = frame.loc[frame["implied_volatility"].notna() & frame["delta"].notna()]
    if expiry is not None:
        target = pd.to_datetime(expiry, utc=True)
        frame = frame.loc[frame["option_expiry"].eq(target)]
    elif not frame.empty:
        frame = frame.loc[frame["option_expiry"].eq(frame.sort_values("days_to_expiry")["option_expiry"].iloc[0])]
    call = frame.loc[frame["option_type"].eq("C")].copy()
    put = frame.loc[frame["option_type"].eq("P")].copy()
    call_iv = None
    put_iv = None
    if not call.empty:
        call_iv = float(call.loc[(call["delta"].abs() - 0.25).abs().idxmin(), "implied_volatility"])
    if not put.empty:
        put_iv = float(put.loc[(put["delta"].abs() - 0.25).abs().idxmin(), "implied_volatility"])
    return {"put_iv_25d": put_iv, "call_iv_25d": call_iv, "skew_25d": put_iv - call_iv if put_iv is not None and call_iv is not None else None}


def expected_move(underlying_price: float | None, implied_volatility: float | None, days_to_expiry: float | None) -> float | None:
    """One-standard-deviation dispersion: S × IV × sqrt(DTE/365)."""

    if underlying_price is None or implied_volatility is None or days_to_expiry is None or days_to_expiry < 0:
        return None
    return float(underlying_price) * float(implied_volatility) * np.sqrt(float(days_to_expiry) / 365.0)


def expiry_summary(chain: pd.DataFrame) -> pd.DataFrame:
    frame = normalize_chain(chain)
    columns = ["option_expiry", "days_to_expiry", "atm_iv", "total_volume", "total_open_interest", "volume_expiry_share", "oi_expiry_share"]
    if frame.empty:
        return pd.DataFrame(columns=columns)
    records = []
    for expiry, group in frame.groupby("option_expiry", dropna=False):
        records.append({
            "option_expiry": expiry,
            "days_to_expiry": group["days_to_expiry"].min(),
            "atm_iv": atm_iv(group, expiry=expiry),
            "total_volume": group["volume"].sum(min_count=1),
            "total_open_interest": group["open_interest"].sum(min_count=1),
        })
    result = pd.DataFrame(records)
    volume_total, oi_total = result["total_volume"].sum(min_count=1), result["total_open_interest"].sum(min_count=1)
    result["volume_expiry_share"] = result["total_volume"] / volume_total if pd.notna(volume_total) and volume_total else np.nan
    result["oi_expiry_share"] = result["total_open_interest"] / oi_total if pd.notna(oi_total) and oi_total else np.nan
    return result.loc[:, columns].sort_values("days_to_expiry")


def classify_iv_term_structure(summary: pd.DataFrame, *, tolerance: float = 1e-6) -> str:
    valid = summary.dropna(subset=["days_to_expiry", "atm_iv"]).sort_values("days_to_expiry")
    if len(valid) < 2:
        return "INSUFFICIENT_DATA"
    changes = valid["atm_iv"].diff().dropna()
    if changes.ge(-tolerance).all() and changes.gt(tolerance).any():
        return "CONTANGO_IV"
    if changes.le(tolerance).all() and changes.lt(-tolerance).any():
        return "BACKWARDATED_IV"
    return "MIXED"


def strike_concentration(chain: pd.DataFrame, *, top_n: int = 5) -> pd.DataFrame:
    frame = normalize_chain(chain)
    columns = ["option_type", "metric", "strike", "value", "share", "underlying_price", "distance_from_underlying", "derivation_class"]
    records = []
    for option_type in ("C", "P"):
        group = frame.loc[frame["option_type"].eq(option_type)]
        for metric in ("open_interest", "volume"):
            values = group.dropna(subset=[metric]).groupby("strike", as_index=False)[metric].sum().sort_values(metric, ascending=False)
            total = values[metric].sum()
            underlying = group["underlying_price"].dropna().iloc[-1] if group["underlying_price"].notna().any() else np.nan
            for row in values.head(top_n).itertuples(index=False):
                value = float(getattr(row, metric))
                records.append({
                    "option_type": option_type, "metric": metric, "strike": float(row.strike), "value": value,
                    "share": value / total if total else np.nan, "underlying_price": underlying,
                    "distance_from_underlying": float(row.strike) / underlying - 1 if pd.notna(underlying) and underlying else np.nan,
                    "derivation_class": "DERIVED",
                })
    return pd.DataFrame(records, columns=columns)


def derive_options_features(chain: pd.DataFrame, previous_snapshot: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Derive descriptive features only when supported by observed chain fields."""

    frame = normalize_chain(chain)
    if frame.empty:
        return {feature: None for feature in DERIVED_FEATURES} | {
            "iv_term_structure_state": "INSUFFICIENT_DATA", "derivation_class": "DERIVED",
            "assumption_dependent_features_included": False,
        }
    activity = options_activity(frame)
    summary = expiry_summary(frame)
    near = summary.iloc[0] if not summary.empty else None
    current_atm = None if near is None or pd.isna(near["atm_iv"]) else float(near["atm_iv"])
    skew = skew_25_delta(frame, expiry=near["option_expiry"] if near is not None else None)
    underlying = frame["underlying_price"].dropna().iloc[-1] if frame["underlying_price"].notna().any() else None
    dte = None if near is None or pd.isna(near["days_to_expiry"]) else float(near["days_to_expiry"])
    concentration = strike_concentration(frame)
    def concentration_metric(option_type: str, metric: str) -> tuple[float | None, float | None]:
        rows = concentration.loc[concentration["option_type"].eq(option_type) & concentration["metric"].eq(metric)]
        if rows.empty:
            return None, None
        closest = rows.loc[rows["distance_from_underlying"].abs().idxmin()]
        return float(closest["share"]), float(closest["distance_from_underlying"])
    call_share, call_distance = concentration_metric("C", "open_interest")
    put_share, put_distance = concentration_metric("P", "open_interest")
    previous = dict(previous_snapshot or {})
    term_slope = None
    valid_term = summary.dropna(subset=["atm_iv", "days_to_expiry"])
    if len(valid_term) >= 2:
        term_slope = float(np.polyfit(valid_term["days_to_expiry"], valid_term["atm_iv"], 1)[0])
    result = {
        **activity,
        "atm_iv": current_atm,
        "atm_iv_change": current_atm - previous["atm_iv"] if current_atm is not None and previous.get("atm_iv") is not None else None,
        "iv_term_slope": term_slope,
        "skew_25d": skew["skew_25d"],
        "skew_change": skew["skew_25d"] - previous["skew_25d"] if skew["skew_25d"] is not None and previous.get("skew_25d") is not None else None,
        "implied_expected_move": expected_move(underlying, current_atm, dte),
        "call_oi_concentration_near_price": call_share,
        "put_oi_concentration_near_price": put_share,
        "nearest_major_call_oi_distance": call_distance,
        "nearest_major_put_oi_distance": put_distance,
        "expiry_oi_concentration": float(summary["oi_expiry_share"].max()) if summary["oi_expiry_share"].notna().any() else None,
        "iv_term_structure_state": classify_iv_term_structure(summary),
        "derivation_class": "DERIVED",
        "assumption_dependent_features_included": False,
    }
    return result


def technical_options_proximity(structures: pd.DataFrame, concentrations: pd.DataFrame) -> pd.DataFrame:
    """Machine-readable proximity only; it does not validate support/resistance."""

    columns = ["structure_type", "technical_price", "option_type", "option_metric", "option_strike", "absolute_distance", "relative_distance", "interpretation_status"]
    records = []
    for structure in structures.itertuples(index=False):
        for option in concentrations.itertuples(index=False):
            distance = float(option.strike) - float(structure.price)
            records.append({
                "structure_type": structure.structure_type, "technical_price": structure.price,
                "option_type": option.option_type, "option_metric": option.metric, "option_strike": option.strike,
                "absolute_distance": distance, "relative_distance": distance / float(structure.price),
                "interpretation_status": "PROXIMITY_ONLY_UNVALIDATED",
            })
    return pd.DataFrame(records, columns=columns)


def archive_path(root: Path, asset: str, timestamp: Any, suffix: str = ".csv") -> Path:
    stamp = pd.Timestamp(timestamp)
    if stamp.tzinfo is None:
        stamp = stamp.tz_localize("UTC")
    return Path(root) / asset.upper() / f"{stamp.strftime('%Y%m%dT%H%M%SZ')}{suffix}"
