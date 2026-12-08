"""Readmission model smoke test and census forecast back-test."""
from datetime import date

import numpy as np
import pandas as pd
import pytest

import census_forecast
import readmission_model


@pytest.fixture(scope="module")
def features(demo_con):
    return readmission_model.load_features(demo_con)


def test_features_known_at_discharge_only(features):
    assert {"readmit_30d", "prior_ip_12m", "ed_visits_6m"} <= set(features.columns)
    assert not {"readmit_encounter_id", "days_to_readmit"} & set(features.columns)


def test_readmission_model_beats_chance_on_holdout(features):
    res = readmission_model.train_and_evaluate(features)
    assert res["test_rows"] > 1000 and res["train_rows"] > res["test_rows"]
    assert res["auc_test"] > 0.65
    assert res["top_decile_lift"] > 2.0
    assert res["deciles"][0]["observed_rate"] > res["deciles"][-1]["observed_rate"]


def test_readmission_model_deterministic(features):
    a = readmission_model.train_and_evaluate(features)["auc_test"]
    b = readmission_model.train_and_evaluate(features)["auc_test"]
    assert a == b


def test_forecast_recovers_known_pattern():
    idx = pd.date_range("2024-01-01", "2025-12-31", freq="D")
    doy = idx.day_of_year.to_numpy()
    y = 150 + 20 * np.cos(2 * np.pi * (doy - 20) / 365.25) + np.where(idx.day_of_week >= 5, -6, 2)
    y = pd.Series(y + np.random.default_rng(0).normal(0, 2, len(idx)), index=idx)
    res = census_forecast.backtest(y, [date(2025, 10, 1), date(2025, 11, 1)])
    assert res["mape_model"] < 0.03


def test_forecast_uses_only_training_data():
    idx = pd.date_range("2024-01-01", "2025-06-30", freq="D")
    y = pd.Series(100 + np.arange(len(idx)) * 0.01, index=idx)
    f1 = census_forecast.fit_forecast(y[y.index < "2025-06-01"])
    y2 = y.copy()
    y2[y2.index >= "2025-06-01"] = 999.0       # corrupt the future
    f2 = census_forecast.fit_forecast(y2[y2.index < "2025-06-01"])
    pd.testing.assert_series_equal(f1, f2)


def test_demo_backtest_beats_seasonal_naive(demo_con):
    y = census_forecast.load_series(demo_con)
    assert y.index.is_monotonic_increasing and y.index.to_series().diff().dropna().dt.days.eq(1).all()
    res = census_forecast.backtest(y, [date(2025, m, 1) for m in range(7, 13)])
    assert len(res["origins"]) == 6
    assert res["mape_model"] < res["mape_seasonal_naive"]
    assert res["mape_model"] < 0.10
