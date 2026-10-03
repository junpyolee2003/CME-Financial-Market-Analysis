"""Leakage-safe fold preprocessing for Part 6B."""
from __future__ import annotations

from dataclasses import dataclass
import numpy as np
import pandas as pd


@dataclass
class FoldPreprocessor:
    numeric_columns: list[str]
    categorical_columns: list[str]
    medians_: pd.Series | None = None
    means_: pd.Series | None = None
    scales_: pd.Series | None = None
    categories_: dict[str, list[str]] | None = None
    fitted_index_max_: pd.Timestamp | None = None

    def fit(self, frame: pd.DataFrame) -> "FoldPreprocessor":
        numeric = frame.reindex(columns=self.numeric_columns).apply(pd.to_numeric, errors="coerce")
        self.medians_ = numeric.median().fillna(0.0)
        filled = numeric.fillna(self.medians_)
        self.means_ = filled.mean().fillna(0.0)
        self.scales_ = filled.std(ddof=0).replace(0, 1.0).fillna(1.0)
        self.categories_ = {
            col: sorted(frame[col].dropna().astype(str).unique().tolist())
            for col in self.categorical_columns if col in frame
        }
        if isinstance(frame.index, pd.DatetimeIndex) and len(frame):
            self.fitted_index_max_ = frame.index.max()
        return self

    def transform(self, frame: pd.DataFrame, *, complete_case: bool = False) -> tuple[np.ndarray, np.ndarray, list[str]]:
        if self.medians_ is None or self.means_ is None or self.scales_ is None or self.categories_ is None:
            raise RuntimeError("preprocessor is not fitted")
        numeric = frame.reindex(columns=self.numeric_columns).apply(pd.to_numeric, errors="coerce")
        valid = numeric.notna().all(axis=1).to_numpy() if complete_case and self.numeric_columns else np.ones(len(frame), dtype=bool)
        filled = numeric.fillna(self.medians_)
        parts = [((filled - self.means_) / self.scales_).to_numpy(dtype=float)]
        names = list(self.numeric_columns)
        for col in self.categorical_columns:
            values = frame[col].astype("string") if col in frame else pd.Series(pd.NA, index=frame.index, dtype="string")
            for category in self.categories_.get(col, []):
                parts.append(values.eq(category).fillna(False).to_numpy(dtype=float)[:, None])
                names.append(f"{col}={category}")
            if complete_case:
                valid &= values.notna().to_numpy()
        matrix = np.column_stack(parts) if parts else np.empty((len(frame), 0))
        return matrix, valid, names


ME_TARGET_OFFSETS = {"ME0": 0, "ME1": 1, "ME2": 2, "ME3": 3}


def calendar_control_column(target: str) -> str | None:
    return f"calendar__days_to_target_{target}" if target in ME_TARGET_OFFSETS else None


def add_calendar_controls(frame: pd.DataFrame) -> pd.DataFrame:
    """Add known-calendar ME controls derived only from observation time."""
    result = frame.copy()
    dates = pd.to_datetime(result["observation_time"], utc=True)
    periods = dates.dt.tz_localize(None).dt.to_period("M")
    for target, offset in ME_TARGET_OFFSETS.items():
        destination = (periods + offset).dt.to_timestamp("M").dt.tz_localize("UTC")
        result[calendar_control_column(target)] = (destination - dates.dt.normalize()).dt.days.astype(float)
    return result
