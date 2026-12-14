"""Daily GB electricity demand model: what drives demand, and how well can we predict it?

A linear regression on things we know in advance: temperature (as heating and cooling degree
days), day of the week, bank holidays, the Christmas period and time of year. It is trained on
2018 to 2024 and scored once on 2025, a year it has never seen.

Two versions are kept on purpose:
- v1 assumes demand keeps falling in a straight line (the 2018 to 2023 pattern).
- v2 gives each year its own level and carries the latest level forward.
v1 missed 2025 badly because demand stopped falling. That miss is a finding in itself.
"""
import holidays
import numpy as np
import pandas as pd
from sklearn.linear_model import LinearRegression

from . import assumptions as A


def features(daily: pd.DataFrame, include_weather: bool = True, trend: bool = False,
             level_years=(), level_as_of: int | None = None) -> pd.DataFrame:
    """Build the model inputs.

    trend: add a straight-line time trend (v1).
    level_years: add one on/off column per year so each year has its own demand level (v2).
    level_as_of: when forecasting, treat every day as belonging to this year's level.
    """
    idx = pd.DatetimeIndex(daily.index)
    X = pd.DataFrame(index=idx)
    if include_weather:
        X["hdd"] = (A.HEATING_BASE_C - daily["temp_c"]).clip(lower=0)
        X["cdd"] = (daily["temp_c"] - A.COOLING_BASE_C).clip(lower=0)
    for d in range(1, 7):  # Monday is the reference day
        X[f"dow_{d}"] = (idx.day_of_week == d).astype(int)
    uk = holidays.UK(subdiv="ENG", years=range(idx.year.min(), idx.year.max() + 1))
    X["bank_holiday"] = idx.normalize().isin(pd.to_datetime(list(uk.keys()))).astype(int)
    X["christmas_period"] = (((idx.month == 12) & (idx.day >= 24)) | ((idx.month == 1) & (idx.day <= 2))).astype(int)
    doy = 2 * np.pi * idx.day_of_year / 365.25
    for k in (1, 2, 3):  # smooth seasonal shape, mainly daylight hours for lighting
        X[f"sin{k}"] = np.sin(k * doy)
        X[f"cos{k}"] = np.cos(k * doy)
    if trend:
        X["trend_years"] = (idx - pd.Timestamp("2018-01-01")).days / 365.25
    years = np.full(len(idx), level_as_of) if level_as_of else idx.year
    for y in level_years:
        X[f"level_{y}"] = (years == y).astype(int)
    covid = np.zeros(len(idx), dtype=int)
    for start, end in A.COVID_PERIODS:
        covid |= (idx >= start) & (idx <= end)
    X["covid_lockdown"] = covid
    return X


def mape(actual, predicted) -> float:
    actual, predicted = np.asarray(actual), np.asarray(predicted)
    return float(np.mean(np.abs(actual - predicted) / actual) * 100)


def seasonal_naive(daily: pd.DataFrame, test_index: pd.DatetimeIndex) -> pd.Series:
    """Baseline: same weekday 52 weeks earlier. A model has to beat this to be worth having."""
    lagged = daily["demand_gw"].shift(364, freq="D")
    return lagged.reindex(test_index)


def _score(actual, predicted) -> dict:
    actual, predicted = np.asarray(actual), np.asarray(predicted)
    return {
        "mape_pct": round(mape(actual, predicted), 2),
        "mae_gw": round(float(np.mean(np.abs(actual - predicted))), 2),
        "bias_gw": round(float(np.mean(actual - predicted)), 2),
    }


def fit_and_score(daily: pd.DataFrame, train_years=A.TRAIN_YEARS, test_year=A.TEST_YEAR) -> dict:
    years = daily.index.year
    train = daily[years.isin(list(train_years))]
    test = daily[years == test_year]
    last_train_year = max(train_years)
    level_years = list(train_years)[1:]  # first year is the reference level

    v1 = LinearRegression().fit(features(train, trend=True), train["demand_gw"])
    v1_pred = v1.predict(features(test, trend=True))

    v2_train_X = features(train, level_years=level_years)
    v2 = LinearRegression().fit(v2_train_X, train["demand_gw"])
    v2_test_X = features(test, level_years=level_years, level_as_of=last_train_year)
    v2_pred = pd.Series(v2.predict(v2_test_X), index=test.index, name="predicted_gw")

    no_weather = LinearRegression().fit(features(train, include_weather=False, level_years=level_years), train["demand_gw"])
    nw_pred = no_weather.predict(features(test, include_weather=False, level_years=level_years, level_as_of=last_train_year))

    naive = seasonal_naive(daily, test.index)
    scores = {
        "v2_latest_level": _score(test["demand_gw"], v2_pred),
        "v2_without_temperature": _score(test["demand_gw"], nw_pred),
        "v1_straight_line_trend": _score(test["demand_gw"], v1_pred),
        "seasonal_naive": _score(test["demand_gw"], naive),
    }
    coefs = dict(zip(v2_train_X.columns, v2.coef_))
    return {
        "train_years": f"{min(train_years)} to {last_train_year}",
        "test_year": test_year,
        "scores": scores,
        "gw_per_heating_degree_day": round(coefs["hdd"], 3),
        "gw_per_cooling_degree_day": round(coefs["cdd"], 3),
        "bank_holiday_gw": round(coefs["bank_holiday"], 2),
        "sunday_vs_monday_gw": round(coefs["dow_6"], 2),
        "yearly_levels_gw": {str(y): round(coefs.get(f"level_{y}", 0.0), 2) for y in train_years},
        "test_actual": test["demand_gw"],
        "test_predicted": v2_pred,
        "model": v2,
    }
