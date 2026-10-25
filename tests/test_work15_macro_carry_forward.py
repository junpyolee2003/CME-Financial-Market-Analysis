"""Regression: slow-release ALFRED values remain usable until a newer release.

Offline/read-only; never invokes a broker or modifies the runtime ledger.
"""
import math
import pandas as pd
from services.trading.bplus.work15.features import macro_last_known_values


def macro(value, received, available=None, observation="2026-09-01"):
    return {
        "kind": "macro", "series": "CPIAUCSL",
        "value": value, "received_at": received,
        "available_at": available or received,
        "observation_date": observation,
    }


def test_monthly_macro_survives_weekend_and_many_days():
    rows = [macro(326.0, "2026-10-20T12:00:00Z")]
    friday = macro_last_known_values(rows, "CPIAUCSL", "2026-10-23T20:55:00Z")
    monday = macro_last_known_values(rows, "CPIAUCSL", "2026-10-26T12:00:00Z")
    assert friday is not None and friday[0] == 326.0
    assert monday is not None and monday[0] == 326.0


def test_sunday_receipt_cannot_retroactively_feed_friday():
    rows = [macro(326.0, "2026-10-25T04:00:00Z")]
    assert macro_last_known_values(rows, "CPIAUCSL", "2026-10-23T20:55:00Z") is None
    assert macro_last_known_values(rows, "CPIAUCSL", "2026-10-26T12:00:00Z")[0] == 326.0


def test_new_release_updates_forward_only():
    rows = [
        macro(326.0, "2026-10-20T12:00:00Z"),
        macro(327.0, "2026-11-12T12:30:00Z", observation="2026-10-01"),
    ]
    assert macro_last_known_values(rows, "CPIAUCSL", "2026-11-11T12:00:00Z")[0] == 326.0
    assert macro_last_known_values(rows, "CPIAUCSL", "2026-11-13T12:00:00Z")[0] == 327.0


def test_unrelated_series_is_not_substituted():
    rows = [macro(326.0, "2026-10-20T12:00:00Z")]
    assert macro_last_known_values(rows, "UNRATE", "2026-10-26T12:00:00Z") is None


def test_frozen_work13_daily_columns_are_explicitly_missing():
    from services.trading.bplus.work15.features import DAILY_FEATURES, sparse_minute_features
    import numpy as np
    idx = pd.date_range("2026-10-23T20:00:00Z", periods=10, freq="min")
    bars = pd.DataFrame({"open":np.full(10,100.0),"high":np.full(10,100.25),
                         "low":np.full(10,99.75),"close":np.full(10,100.0),
                         "volume":np.full(10,10.0)}, index=idx)
    bars["segment"]=1
    frame=sparse_minute_features(bars)
    assert not frame.empty
    assert all(column in frame.columns for column in DAILY_FEATURES)
    assert frame[list(DAILY_FEATURES)].isna().all().all()
