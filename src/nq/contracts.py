"""Deterministic, traceable NQ individual-contract continuation interface."""

from __future__ import annotations

import re

import numpy as np
import pandas as pd


NQ_MONTH_CODES = {"H": 3, "M": 6, "U": 9, "Z": 12}
ROLL_METHODS = {"volume_roll", "open_interest_roll", "fixed_days_before_expiry"}
ADJUSTMENT_METHODS = {"unadjusted", "difference_adjusted", "ratio_adjusted"}
REQUIRED_CONTRACT_COLUMNS = {
    "date",
    "contract",
    "open",
    "high",
    "low",
    "close",
    "settlement",
    "volume",
    "open_interest",
    "expiration_date",
}


def parse_contract(contract: str) -> tuple[int, int]:
    """Return delivery year/month for a quarterly NQ symbol such as NQH25."""

    match = re.fullmatch(r"NQ([HMUZ])(\d{2}|\d{4})", str(contract).upper())
    if not match:
        raise ValueError(f"invalid quarterly NQ contract: {contract}")
    code, raw_year = match.groups()
    year = int(raw_year)
    if len(raw_year) == 2:
        year += 2000 if year < 70 else 1900
    return year, NQ_MONTH_CODES[code]


def contract_sort_key(contract: str) -> tuple[int, int, str]:
    year, month = parse_contract(contract)
    return year, month, str(contract)


def sort_contracts(contracts: list[str]) -> list[str]:
    return sorted(contracts, key=contract_sort_key)


def _prepare_contracts(frame: pd.DataFrame) -> pd.DataFrame:
    missing = sorted(REQUIRED_CONTRACT_COLUMNS.difference(frame.columns))
    if missing:
        raise ValueError(f"contract data missing columns: {missing}")
    work = frame.copy()
    work["date"] = pd.to_datetime(work["date"], errors="raise").dt.normalize()
    work["expiration_date"] = pd.to_datetime(work["expiration_date"], errors="raise").dt.normalize()
    if work.duplicated(["date", "contract"]).any():
        raise ValueError("duplicate date/contract pairs are not allowed")
    for contract in work["contract"].unique():
        parse_contract(contract)
    for column in ("open", "high", "low", "close", "settlement", "volume", "open_interest"):
        work[column] = pd.to_numeric(work[column], errors="raise")
    order = {contract: index for index, contract in enumerate(sort_contracts(work["contract"].unique().tolist()))}
    work["contract_order"] = work["contract"].map(order).astype(int)
    return work.sort_values(["date", "contract_order"]).reset_index(drop=True)


def _active_contracts(
    frame: pd.DataFrame,
    *,
    roll_method: str,
    fixed_days_before_expiry: int,
) -> pd.DataFrame:
    selected: list[pd.Series] = []
    minimum_order = 0
    for current_date, group in frame.groupby("date", sort=True):
        candidates = group.loc[
            group["expiration_date"].ge(current_date)
            & group["contract_order"].ge(minimum_order)
        ].copy()
        if candidates.empty:
            continue
        if roll_method in {"volume_roll", "open_interest_roll"}:
            metric = "volume" if roll_method == "volume_roll" else "open_interest"
            candidates = candidates.sort_values(
                [metric, "contract_order"], ascending=[False, True]
            )
            chosen = candidates.iloc[0]
        else:
            candidates = candidates.sort_values("contract_order")
            chosen = candidates.iloc[0]
            cutoff = chosen["expiration_date"] - pd.offsets.BDay(fixed_days_before_expiry)
            if current_date >= cutoff and len(candidates) > 1:
                chosen = candidates.iloc[1]
        minimum_order = max(minimum_order, int(chosen["contract_order"]))
        selected.append(chosen)
    if not selected:
        raise ValueError("no active contract could be selected")
    return pd.DataFrame(selected).sort_values("date").reset_index(drop=True)


def reconstruct_continuous(
    contracts: pd.DataFrame,
    *,
    roll_method: str,
    adjustment_method: str,
    fixed_days_before_expiry: int = 5,
) -> pd.DataFrame:
    """Build a deterministic series while retaining raw roll traceability.

    ``market_return`` uses the selected contract's own previous observation on a
    roll date, preventing the inter-contract price gap from being interpreted as
    a market return.  ``roll_gap`` records that gap explicitly.
    """

    if roll_method not in ROLL_METHODS:
        raise ValueError(f"unsupported roll method: {roll_method}")
    if adjustment_method not in ADJUSTMENT_METHODS:
        raise ValueError(f"unsupported adjustment method: {adjustment_method}")
    if fixed_days_before_expiry < 0:
        raise ValueError("fixed_days_before_expiry must be non-negative")
    prepared = _prepare_contracts(contracts)
    active = _active_contracts(
        prepared,
        roll_method=roll_method,
        fixed_days_before_expiry=fixed_days_before_expiry,
    )
    active["roll_flag"] = active["contract"].ne(active["contract"].shift(1))
    active.loc[active.index[0], "roll_flag"] = False
    active["roll_from"] = active["contract"].shift(1).where(active["roll_flag"])
    active["roll_to"] = active["contract"].where(active["roll_flag"])
    active["raw_close"] = active["close"]
    prior_values = []
    for row in active.itertuples(index=False):
        history = prepared.loc[
            prepared["contract"].eq(row.contract) & prepared["date"].lt(row.date),
            ["date", "close"],
        ].tail(1)
        prior_values.append(history.close.iloc[0] if not history.empty else np.nan)
    active["previous_same_contract_close"] = prior_values
    active["market_return"] = active["raw_close"] / active["previous_same_contract_close"] - 1.0
    active["roll_gap"] = np.nan
    for index in active.index[active["roll_flag"]]:
        previous_contract = active.at[index, "roll_from"]
        date_value = active.at[index, "date"]
        old = prepared.loc[
            prepared["date"].eq(date_value) & prepared["contract"].eq(previous_contract),
            "close",
        ]
        if old.empty:
            old = prepared.loc[
                prepared["date"].lt(date_value) & prepared["contract"].eq(previous_contract),
                "close",
            ].tail(1)
        if not old.empty:
            active.at[index, "roll_gap"] = active.at[index, "raw_close"] - float(old.iloc[-1])

    if adjustment_method == "unadjusted":
        active["continuous_close"] = active["raw_close"]
    elif adjustment_method == "difference_adjusted":
        cumulative = active["roll_gap"].fillna(0.0).cumsum()
        active["continuous_close"] = active["raw_close"] - cumulative
    else:
        factors = pd.Series(1.0, index=active.index)
        for index in active.index[active["roll_flag"] & active["roll_gap"].notna()]:
            old_price = active.at[index, "raw_close"] - active.at[index, "roll_gap"]
            if old_price <= 0 or active.at[index, "raw_close"] <= 0:
                raise ValueError("ratio adjustment requires positive roll prices")
            factors.at[index] = active.at[index, "raw_close"] / old_price
        active["continuous_close"] = active["raw_close"] / factors.cumprod()
    active["continuous_return"] = active["continuous_close"].pct_change()
    active["roll_method"] = roll_method
    active["adjustment_method"] = adjustment_method
    columns = [
        "date",
        "contract",
        "roll_flag",
        "roll_from",
        "roll_to",
        "raw_close",
        "continuous_close",
        "market_return",
        "continuous_return",
        "roll_gap",
        "volume",
        "open_interest",
        "expiration_date",
        "roll_method",
        "adjustment_method",
    ]
    return active[columns].rename(columns={"contract": "active_contract"})
