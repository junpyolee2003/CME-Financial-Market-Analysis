import numpy as np
import pandas as pd

from src.analysis.silver_research import (assign_bucket, bh_fdr, evidence_grade, fibonacci, historical_rows,
                                          interaction_cells, lag_daily, monthly_available, newey_west_ols,
                                          quantile_edges, support_resistance, target_panel, technical_indicators,
                                          trade_plans)


def prices(n=400, start="2025-01-01", seed=0):
    rng = np.random.default_rng(seed)
    close = 50 * np.exp(np.cumsum(rng.normal(0, 0.01, n)))
    dates = pd.bdate_range(start, periods=n)
    return pd.DataFrame({"date": dates, "Open": close, "High": close * 1.01, "Low": close * 0.99, "Close": close,
                         "Volume": 100})


def test_forward_return_uses_future_close_only():
    p = prices(30)
    panel = target_panel(p)
    assert np.isclose(panel.fwd_5d.iloc[0], p.Close.iloc[5] / p.Close.iloc[0] - 1)
    assert panel.fwd_5d.iloc[-5:].isna().all()


def test_roll_suspect_window_excludes_entry_day():
    p = prices(30)
    panel = target_panel(p, return_suspects=[p.date.iloc[10]])
    assert not panel.roll_suspect_5d.iloc[10]          # suspect on the entry day itself is outside (t, t+h]
    assert panel.roll_suspect_5d.iloc[5] and panel.roll_suspect_5d.iloc[9]
    assert not panel.roll_suspect_5d.iloc[4]


def test_historical_rows_require_exit_inside_sample():
    p = prices(40, start="2025-12-01")
    panel = target_panel(p)
    rows = historical_rows(panel, 5)
    assert rows.any() and panel.loc[rows, "exit_date_5d"].max() <= pd.Timestamp("2025-12-31")


def test_daily_macro_is_lagged_one_session():
    s = pd.DataFrame({"date": pd.bdate_range("2026-01-05", periods=3), "value": [1.0, 2.0, 3.0]})
    out = lag_daily(s, "x")
    assert out.x.tolist()[1:] == [1.0, 2.0] and np.isnan(out.x.iloc[0])


def test_monthly_value_available_after_publication_lag():
    f = pd.DataFrame({"date": pd.to_datetime(["2026-08-31"]), "v": [1.0]})
    out = monthly_available(f, ["v"], lag_months=1)
    assert out.available_from.iloc[0] == pd.Timestamp("2026-10-01")


def test_bh_fdr_matches_hand_calculation():
    q = bh_fdr(pd.Series([0.01, 0.04, 0.03, 0.20]))
    assert np.allclose(q.values, [0.04, 0.0533333, 0.0533333, 0.20])


def test_newey_west_slope_and_reduces_to_ols_se_without_lags():
    rng = np.random.default_rng(1)
    x = rng.normal(size=500)
    y = 2 * x + rng.normal(size=500)
    r = newey_west_ols(y, x, 0)
    X = np.column_stack([np.ones(500), x])
    beta = np.linalg.lstsq(X, y, rcond=None)[0]
    resid = y - X @ beta
    white = np.linalg.inv(X.T @ X) @ (X * resid[:, None]).T @ (X * resid[:, None]) @ np.linalg.inv(X.T @ X)
    assert np.isclose(r["beta"], beta[1]) and np.isclose(r["se"], np.sqrt(white[1, 1]))


def test_bucket_edges_assign_extremes_to_end_buckets():
    v = pd.Series(np.arange(100, dtype=float))
    edges = quantile_edges(v, 5)
    b = assign_bucket(pd.Series([-5.0, 50.0, 500.0]), edges)
    assert b.tolist() == [1, 3, 5]


def test_evidence_grade_rules():
    assert evidence_grade(0.01, 0.01, True, 0.8) == "relatively robust"
    assert evidence_grade(0.08, 0.06, True, 0.3) == "usable"
    assert evidence_grade(0.01, 0.01, False, 0.9) == "weak"


def test_interaction_marks_small_cells_insufficient():
    f = pd.DataFrame({"a": ["x"] * 30 + ["y"] * 5, "b": ["k"] * 35, "t": np.r_[np.full(30, 0.05), np.zeros(5)]})
    out = interaction_cells(f, "a", "b", "t", min_n=20, permutations=50, bootstrap=50, seed=0).set_index("bucket_a")
    assert out.loc["y", "label"] == "insufficient" and out.loc["x", "n"] == 30


def test_trade_plan_rules_and_target_distance():
    ind = technical_indicators(prices(400))
    lv = support_resistance(ind)
    long, short = trade_plans(ind, lv)
    atr = lv["atr14"]
    assert np.isclose(long.entry_low, lv["range_high_60d"] + 0.05 * atr)
    assert np.isclose(long.stop, lv["range_high_60d"] - 0.5 * atr)
    assert long.target1 >= long.entry_low + atr
    assert np.isclose(short.target1, lv["range_low_60d"] - 0.382 * (lv["range_high_60d"] - lv["range_low_60d"]))
    assert long.r(long.target1) > 0 and short.r(short.target2) > short.r(short.target1)


def test_fibonacci_direction_follows_swing_order():
    p = prices(300)
    p.loc[50, "High"] = 200.0   # early high, later low -> downswing
    p.loc[250, "Low"] = 10.0
    fib = fibonacci(technical_indicators(p))
    assert fib.direction.iloc[0] == "downswing"
    assert np.isclose(fib.level.iloc[0], 10 + 0.236 * 190)
