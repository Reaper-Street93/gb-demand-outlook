"""Load and clean NESO half-hourly demand and Open-Meteo temperatures.

Key idea: NESO's "ND" (national demand) is what the transmission grid sees. Rooftop solar and
small wind farms sit inside the distribution network, so they hide some real demand. Adding the
embedded wind and solar estimates back gives "underlying demand", which is what people and
businesses actually use. That is the series we forecast.
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd

from . import assumptions as A

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw"
PROCESSED = ROOT / "data" / "processed"


def parse_settlement_dates(raw: pd.Series) -> pd.Series:
    """NESO changed date formats over the years: 01-JAN-2018, 31-Dec-23, 2025-01-12.

    Each format is parsed explicitly. A single "guess the format" parser with dayfirst=True
    silently read 2025-01-12 as 1 December, which scrambled every day from the 1st to the 12th.
    """
    text = raw.astype(str).str.strip().str.title()
    out = pd.Series(pd.NaT, index=raw.index, dtype="datetime64[ns]")
    patterns = {
        r"^\d{4}-\d{2}-\d{2}$": "%Y-%m-%d",
        r"^\d{2}-[A-Za-z]{3}-\d{4}$": "%d-%b-%Y",
        r"^\d{2}-[A-Za-z]{3}-\d{2}$": "%d-%b-%y",
    }
    for pattern, fmt in patterns.items():
        mask = text.str.match(pattern)
        out[mask] = pd.to_datetime(text[mask], format=fmt)
    if out.isna().any():
        raise ValueError(f"Unrecognised date format: {text[out.isna()].iloc[0]!r}")
    return out


def settlement_to_utc(dates: pd.Series, periods: pd.Series) -> pd.Series:
    """Period 1 starts at local midnight. Clock-change days have 46 or 50 periods, so we count
    half-hours from midnight in UTC rather than assuming every day has 48."""
    midnight_utc = dates.dt.tz_localize("Europe/London").dt.tz_convert("UTC")
    return midnight_utc + pd.to_timedelta((periods - 1) * 30, unit="min")


def load_demand(years=range(2018, 2027)) -> pd.DataFrame:
    frames = []
    for year in years:
        df = pd.read_csv(RAW / f"demand_{year}.csv")
        df.columns = df.columns.str.upper()
        if "FORECAST_ACTUAL_INDICATOR" in df.columns:  # the current-year file mixes in forecasts
            df = df[df["FORECAST_ACTUAL_INDICATOR"] == "A"]
        frames.append(df)
    df = pd.concat(frames, ignore_index=True)

    df["date"] = parse_settlement_dates(df["SETTLEMENT_DATE"])
    df["period"] = df["SETTLEMENT_PERIOD"].astype(int)
    df["time_utc"] = settlement_to_utc(df["date"], df["period"])

    out = pd.DataFrame({
        "time_utc": df["time_utc"],
        "date": df["date"],
        "period": df["period"],
        "nd_mw": df["ND"].astype(float),
        "embedded_wind_mw": df["EMBEDDED_WIND_GENERATION"].astype(float),
        "embedded_wind_cap_mw": df["EMBEDDED_WIND_CAPACITY"].astype(float),
        "embedded_solar_mw": df["EMBEDDED_SOLAR_GENERATION"].astype(float),
        "embedded_solar_cap_mw": df["EMBEDDED_SOLAR_CAPACITY"].astype(float),
    })
    report = {"rows_loaded": len(out)}

    # Data quality checks: duplicates and impossible values are dropped, and we count them.
    before = len(out)
    out = out.drop_duplicates("time_utc", keep="last")
    report["duplicates_dropped"] = before - len(out)
    bad = (out["nd_mw"] <= 0) | out[["embedded_wind_mw", "embedded_solar_mw"]].lt(0).any(axis=1)
    report["invalid_rows_dropped"] = int(bad.sum())
    out = out[~bad].sort_values("time_utc").reset_index(drop=True)

    out["underlying_mw"] = out["nd_mw"] + out["embedded_wind_mw"] + out["embedded_solar_mw"]
    out["wind_cf"] = (out["embedded_wind_mw"] / out["embedded_wind_cap_mw"]).clip(0, 1)
    out["solar_cf"] = (out["embedded_solar_mw"] / out["embedded_solar_cap_mw"]).clip(0, 1)
    report["rows_clean"] = len(out)
    out.attrs["report"] = report
    return out


def load_temperature() -> pd.DataFrame:
    """Population-weighted hourly GB temperature from 6 cities."""
    series = []
    for city, weight in A.CITY_WEIGHTS.items():
        hourly = json.loads((RAW / "weather" / f"{city}.json").read_text())["hourly"]
        s = pd.Series(hourly["temperature_2m"], index=pd.to_datetime(hourly["time"], utc=True), dtype=float)
        series.append(s * weight)
    total_weight = sum(A.CITY_WEIGHTS.values())
    temp = (pd.concat(series, axis=1).sum(axis=1, min_count=len(series)) / total_weight).rename("temp_c")
    return temp.to_frame()


def daily_dataset(demand: pd.DataFrame, temp: pd.DataFrame) -> pd.DataFrame:
    """One row per day: average underlying demand (GW) and average temperature."""
    daily = demand.groupby("date").agg(
        demand_gw=("underlying_mw", "mean"),
        peak_gw=("underlying_mw", "max"),
        periods=("period", "count"),
    )
    daily["demand_gw"] /= 1000
    daily["peak_gw"] /= 1000
    # Keep only complete days (46 to 50 half-hours depending on clock changes).
    daily = daily[daily["periods"] >= 46]

    local = temp.copy()
    local["date"] = local.index.tz_convert("Europe/London").normalize().tz_localize(None)
    daily_temp = local.groupby("date")["temp_c"].mean()
    daily = daily.join(daily_temp, how="inner")
    daily.index.name = "date"
    return daily.drop(columns="periods")


def build_processed() -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    demand = load_demand()
    temp = load_temperature()
    daily = daily_dataset(demand, temp)
    PROCESSED.mkdir(parents=True, exist_ok=True)
    daily.round(4).to_csv(PROCESSED / "daily_demand_temperature.csv")
    return demand, daily, demand.attrs["report"]
