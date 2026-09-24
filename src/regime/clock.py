"""Growth-momentum x inflation-momentum macro clock.

The clock is an auxiliary view of the frozen macro regime baseline. It does not
refit K-means, change Economic Engine scores, or replace the final regime.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Iterable, Mapping


DEFAULT_BOUNDARY = 0.0
DEFAULT_WARNING_BAND = 0.10

_CLOCK_LABELS = {
    (True, True): "Reflation",
    (True, False): "Goldilocks_Disinflation",
    (False, True): "Stagflation_Pressure",
    (False, False): "Disinflationary_Slowdown",
}


@dataclass(frozen=True)
class ClockReading:
    """One macro-clock classification.

    ``boundary_distance`` and ``near_boundary`` are stability diagnostics. They
    do not change the quadrant label.
    """

    growth_momentum: float
    inflation_momentum: float
    growth_direction: str
    inflation_direction: str
    quadrant_code: str
    macro_clock: str
    boundary_distance: float
    near_boundary: bool


def _finite_float(value: Any, name: str) -> float:
    try:
        result = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} must be a finite number, got {value!r}.") from exc

    if not math.isfinite(result):
        raise ValueError(f"{name} must be a finite number, got {value!r}.")
    return result


def classify_point(
    growth_momentum: float,
    inflation_momentum: float,
    *,
    boundary: float = DEFAULT_BOUNDARY,
    warning_band: float = DEFAULT_WARNING_BAND,
) -> ClockReading:
    """Classify one observation using fixed zero-boundary quadrants.

    Values equal to the boundary are assigned to ``Rising``. The warning band
    only flags observations close to either axis and never changes the label.
    """

    growth = _finite_float(growth_momentum, "growth_momentum")
    inflation = _finite_float(inflation_momentum, "inflation_momentum")
    split = _finite_float(boundary, "boundary")
    band = _finite_float(warning_band, "warning_band")
    if band < 0:
        raise ValueError("warning_band must be non-negative.")

    growth_rising = growth >= split
    inflation_rising = inflation >= split
    growth_sign = "+" if growth_rising else "-"
    inflation_sign = "+" if inflation_rising else "-"
    distance = min(abs(growth - split), abs(inflation - split))

    return ClockReading(
        growth_momentum=growth,
        inflation_momentum=inflation,
        growth_direction="Rising" if growth_rising else "Falling",
        inflation_direction="Rising" if inflation_rising else "Falling",
        quadrant_code=f"G{growth_sign}_I{inflation_sign}",
        macro_clock=_CLOCK_LABELS[(growth_rising, inflation_rising)],
        boundary_distance=distance,
        near_boundary=distance <= band,
    )


def classify_records(
    records: Iterable[Mapping[str, Any]],
    *,
    growth_col: str = "Growth_Momentum",
    inflation_col: str = "Inflation_Momentum",
    boundary: float = DEFAULT_BOUNDARY,
    warning_band: float = DEFAULT_WARNING_BAND,
) -> list[dict[str, Any]]:
    """Classify mapping records without requiring pandas."""

    output: list[dict[str, Any]] = []
    for record in records:
        if growth_col not in record or inflation_col not in record:
            missing = [
                name
                for name in (growth_col, inflation_col)
                if name not in record
            ]
            raise KeyError(f"Missing required clock columns: {missing}")

        reading = classify_point(
            record[growth_col],
            record[inflation_col],
            boundary=boundary,
            warning_band=warning_band,
        )
        row = dict(record)
        row.update(
            {
                "Growth_Direction": reading.growth_direction,
                "Inflation_Direction": reading.inflation_direction,
                "Clock_Quadrant": reading.quadrant_code,
                "Macro_Clock": reading.macro_clock,
                "Clock_Boundary_Distance": reading.boundary_distance,
                "Clock_Near_Boundary": reading.near_boundary,
            }
        )
        output.append(row)
    return output


def classify_frame(
    frame: Any,
    *,
    growth_col: str = "Growth_Momentum",
    inflation_col: str = "Inflation_Momentum",
    boundary: float = DEFAULT_BOUNDARY,
    warning_band: float = DEFAULT_WARNING_BAND,
) -> Any:
    """Return a pandas DataFrame with clock columns appended.

    Missing or non-numeric momentum values remain in the output and receive
    nullable clock fields. Rows are never dropped implicitly.
    """

    try:
        import pandas as pd
    except ImportError as exc:  # pragma: no cover - depends on caller environment
        raise RuntimeError("classify_frame requires pandas.") from exc

    missing = [
        name
        for name in (growth_col, inflation_col)
        if name not in frame.columns
    ]
    if missing:
        raise KeyError(f"Missing required clock columns: {missing}")

    result = frame.copy()
    if not result.index.is_unique:
        raise ValueError("classify_frame requires a unique index.")

    growth = pd.to_numeric(result[growth_col], errors="coerce")
    inflation = pd.to_numeric(result[inflation_col], errors="coerce")
    valid = growth.notna() & inflation.notna()

    output_columns = {
        "Growth_Direction": pd.Series(pd.NA, index=result.index, dtype="string"),
        "Inflation_Direction": pd.Series(pd.NA, index=result.index, dtype="string"),
        "Clock_Quadrant": pd.Series(pd.NA, index=result.index, dtype="string"),
        "Macro_Clock": pd.Series(pd.NA, index=result.index, dtype="string"),
        "Clock_Boundary_Distance": pd.Series(float("nan"), index=result.index),
        "Clock_Near_Boundary": pd.Series(pd.NA, index=result.index, dtype="boolean"),
    }
    for name, values in output_columns.items():
        result[name] = values

    if valid.any():
        classified = classify_records(
            (
                {
                    growth_col: growth.loc[index],
                    inflation_col: inflation.loc[index],
                }
                for index in result.index[valid]
            ),
            growth_col=growth_col,
            inflation_col=inflation_col,
            boundary=boundary,
            warning_band=warning_band,
        )
        classified_by_index = zip(result.index[valid], classified)
        for index, row in classified_by_index:
            for column in output_columns:
                result.at[index, column] = row[column]

    return result
