from pathlib import Path

import pandas as pd

from src.gbdo import model

DAILY = Path(__file__).resolve().parents[1] / "data" / "processed" / "daily_demand_temperature.csv"


def load():
    return pd.read_csv(DAILY, parse_dates=["date"], index_col="date")


def test_model_beats_the_naive_baseline_on_a_year_it_never_saw():
    scores = model.fit_and_score(load())["scores"]
    assert scores["v2_latest_level"]["mape_pct"] < scores["seasonal_naive"]["mape_pct"]


def test_temperature_adds_information():
    scores = model.fit_and_score(load())["scores"]
    assert scores["v2_latest_level"]["mape_pct"] < scores["v2_without_temperature"]["mape_pct"]


def test_colder_weather_raises_demand():
    assert model.fit_and_score(load())["gw_per_heating_degree_day"] > 0
