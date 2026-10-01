"""NASDAQ-100 Part 0 data infrastructure.

This package contains collection, contract-continuation interfaces, as-of
controls, and quality checks.  It intentionally contains no investment signal,
forecast, scenario, backtest, or strategy logic.
"""

from .data import NQSourceSpec, filter_as_of, load_source_specs
from .quality import freshness_status, validate_ohlc

__all__ = [
    "NQSourceSpec",
    "filter_as_of",
    "freshness_status",
    "load_source_specs",
    "validate_ohlc",
]
