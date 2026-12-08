"""Daily network midnight-census forecast with a rolling-origin back-test.

Model: ordinary least squares on trend + day-of-week dummies + annual Fourier terms (k=2), with a
level correction equal to the mean residual of the last 14 training days. Pure numpy, so it can be
ported to any warehouse ML function or a scheduled Python job.
Baselines: seasonal naive (same weekday last week) and "same weekday last year" (t-364).
"""
from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd

HORIZON = 28
LEVEL_WINDOW = 14
FOURIER_K = 2


def design(dates: pd.DatetimeIndex, t0: pd.Timestamp) -> np.ndarray:
    t = (dates - t0).days.to_numpy(dtype=float)
    cols = [np.ones_like(t), t / 365.25]
    dow = dates.day_of_week.to_numpy()
    cols += [(dow == k).astype(float) for k in range(1, 7)]
    doy = dates.day_of_year.to_numpy(dtype=float)
    for k in range(1, FOURIER_K + 1):
        cols += [np.sin(2 * np.pi * k * doy / 365.25), np.cos(2 * np.pi * k * doy / 365.25)]
    return np.column_stack(cols)


def fit_forecast(y: pd.Series, horizon: int = HORIZON) -> pd.Series:
    """y: daily series indexed by DatetimeIndex (no gaps). Returns forecast for the next `horizon` days."""
    t0 = y.index[0]
    X = design(y.index, t0)
    beta, *_ = np.linalg.lstsq(X, y.to_numpy(dtype=float), rcond=None)
    resid = y.to_numpy() - X @ beta
    level = resid[-LEVEL_WINDOW:].mean()
    fidx = pd.date_range(y.index[-1] + pd.Timedelta(days=1), periods=horizon, freq="D")
    return pd.Series(design(fidx, t0) @ beta + level, index=fidx)


def mape(actual, pred) -> float:
    a, p = np.asarray(actual, float), np.asarray(pred, float)
    return float(np.mean(np.abs(a - p) / a))


def backtest(y: pd.Series, origins: list[date], horizon: int = HORIZON) -> dict:
    rows, series = [], []
    for o in origins:
        o = pd.Timestamp(o)
        train = y[y.index < o]
        actual = y[(y.index >= o) & (y.index < o + pd.Timedelta(days=horizon))]
        fc = fit_forecast(train, horizon).loc[actual.index]
        last_week = train.iloc[-7:].to_numpy()
        snaive = np.resize(last_week, len(actual))
        lastyear = y.reindex(actual.index - pd.Timedelta(days=364)).to_numpy()
        rows.append({"origin": o.date().isoformat(), "days": int(len(actual)),
                     "mape_model": mape(actual, fc), "mape_seasonal_naive": mape(actual, snaive),
                     "mape_same_weekday_last_year": mape(actual, lastyear)})
        series += [{"date": d.date().isoformat(), "actual": float(a), "forecast": float(f)}
                   for d, a, f in zip(actual.index, actual, fc)]
    df = pd.DataFrame(rows)
    return {
        "method": "OLS trend + day-of-week + annual Fourier(k=2) + 14-day level correction",
        "horizon_days": horizon, "origins": rows,
        "mape_model": float(df.mape_model.mean()),
        "mape_seasonal_naive": float(df.mape_seasonal_naive.mean()),
        "mape_same_weekday_last_year": float(df.mape_same_weekday_last_year.mean()),
        "series": series,
    }


def load_series(con) -> pd.Series:
    df = con.execute("SELECT census_date, midnight_census FROM vw_census_network_daily ORDER BY 1").df()
    return pd.Series(df.midnight_census.to_numpy(dtype=float), index=pd.DatetimeIndex(df.census_date), name="census")


if __name__ == "__main__":
    import json
    import pipeline
    y = load_series(pipeline.build())
    res = backtest(y, [date(2025, m, 1) for m in range(7, 13)])
    print(json.dumps({k: v for k, v in res.items() if k != "series"}, indent=2))
