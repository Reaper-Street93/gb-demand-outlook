"""2030 demand and supply scenarios built from NESO's published tables.

Method: start from what GB actually used in 2025, half-hour by half-hour, then add the CHANGE
between 2025 and 2030 that each NESO scenario expects for each new load. Using the change, not
the total, avoids mixing NESO's demand definitions with the half-hourly data's definitions.
"""
from pathlib import Path

import numpy as np
import pandas as pd

from . import assumptions as A

RAW = Path(__file__).resolve().parents[2] / "data" / "raw"
HALF_HOURS_PER_YEAR = 8760 * 2

# Which rows of each NESO table make up each demand driver.
FES_ITEMS = {
    "EVs": ["Residential Electric Vehicles Demand (EVs)", "Commercial Electric Vehicles Demand (EVs)"],
    "Data centres": ["Data Centre Demand"],
    "Electric heating": ["Residential Heat Pumps", "Residential District Heat Demand",
                         "Residential Storage Heat", "Residential Resistive Heat Demand"],
    "Hydrogen electrolysis": ["GBFES Customer Demand: Networked Electrolysis"],
    "Total": ["GBFES System Demand: Total"],
}
TYO_ITEMS = {
    "EVs": ["Residential Electric Vehicles", "Commercial Electric Vehicles"],
    "Data centres": ["Data Centres"],
    "Electric heating": ["Residential Space Heating & Hot Water", "Commercial Space Heating & Hot Water",
                         "Industrial Space Heating & Hot Water"],
    "Hydrogen electrolysis": ["Networked Electrolysis"],
    "Total": ["Total System Demand"],
}
DRIVERS = ["EVs", "Data centres", "Electric heating", "Hydrogen electrolysis"]


def _table(kind: str, scenario: str) -> tuple[pd.DataFrame, str]:
    if scenario == "Ten Year Outlook":
        return pd.read_csv(RAW / f"10yo2026_{kind}_v001.csv"), "Scenario"
    return pd.read_csv(RAW / f"fes2025_{kind}_v006.csv"), "Pathway"


def demand_changes_twh(scenario: str, start: str = "2025", end: str = "2030") -> dict:
    """Change in annual demand (TWh) from 2025 to 2030 for each driver, plus everything else."""
    df, col = _table("ed1", scenario)
    items = TYO_ITEMS if scenario == "Ten Year Outlook" else FES_ITEMS
    df = df[(df[col] == scenario) & (df["Unit"] == "GWh")]
    out = {}
    for driver, names in items.items():
        rows = df[df["Data item"].str.strip().isin(names)]
        if len(rows) != len(names):
            raise KeyError(f"{scenario}: expected {names}, found {rows['Data item'].tolist()}")
        out[driver] = float((rows[end].sum() - rows[start].sum()) / 1000)
    out["Everything else"] = out["Total"] - sum(out[d] for d in DRIVERS)
    out["Data centres 2030 TWh"] = float(df[df["Data item"].str.strip().isin(items["Data centres"])][end].sum() / 1000)
    return out


def supply_2030(scenario: str) -> dict:
    """Installed capacity (GW) and storage energy (GWh) in 2030 for the dispatch model."""
    df, col = _table("es1", scenario)
    df = df[df[col] == scenario]
    cap = df[df["Variable"] == "Capacity (MW)"]
    energy = df[df["Variable"] == "Storage Capacity (GWh)"]

    def gw(types=None, subtypes=None) -> float:
        rows = cap
        if types:
            rows = rows[rows["Type"].isin(types)]
        if subtypes:
            rows = rows[rows["SubType"].isin(subtypes)]
        return float(rows["2030"].sum() / 1000)

    return {
        "nuclear": gw(["Nuclear"]),
        "offshore_wind": gw(["Offshore Wind"]),
        "onshore_wind": gw(["Onshore Wind"]),
        "solar": gw(["Solar PV"]),
        "hydro": gw(["Hydro"]),
        "waste_and_other_renewables": gw(["Waste", "Other Renewable"]),
        "biomass": gw(["Biomass", "CCS Biomass"]),
        "ccgt": gw(subtypes=["CCGT", "Gas CCGT CHP", "Gas CHP", "CCS Gas"]),
        "peakers": gw(subtypes=["OCGT", "Gas Reciprocating Engines", "Diesel", "Fuel Oil", "Hydrogen Peaking"]),
        "battery_gw": gw(["Battery"]),
        "battery_gwh": float(energy[energy["Type"] == "Battery"]["2030"].sum()),
        "ldes_gw": gw(["Long Duration Energy Storage"]),
        "ldes_gwh": float(energy[energy["Type"] == "Long Duration Energy Storage"]["2030"].sum()),
        "interconnectors": A.INTERCONNECTOR_GW,
    }


def shape(weights) -> np.ndarray:
    w = np.asarray(weights, dtype=float)
    return w / w.mean()


def add_2030_load(base_mw: pd.Series, changes: dict, hdd: pd.Series, annual_hdd: float) -> pd.Series:
    """Add the 2025-to-2030 change for each driver to a half-hourly 2025 demand series (MW).

    base_mw must be indexed by (date, period) style half-hours with a 'period' level 1 to 50.
    hdd gives each half-hour's daily heating degree days, so heating demand lands in cold weather.
    """
    periods = base_mw.index.get_level_values("period").to_numpy()
    slot = np.clip(periods - 1, 0, 47)  # clock-change days reuse the nearest slot
    twh_to_avg_mw = 1e6 / 8760

    ev = changes["EVs"] * twh_to_avg_mw * shape(A.EV_SHAPE_WEIGHTS)[slot]
    flat = (changes["Data centres"] + changes["Hydrogen electrolysis"] + changes["Everything else"]) * twh_to_avg_mw
    # Heating: the year's extra TWh shared out in proportion to each day's heating degree days.
    heat_mwh_per_hdd = changes["Electric heating"] * 1e6 / annual_hdd
    heat_daily_avg_mw = hdd.to_numpy() * heat_mwh_per_hdd / 24
    heat = heat_daily_avg_mw * shape(A.HEAT_SHAPE_WEIGHTS)[slot]
    return base_mw + ev + flat + heat
