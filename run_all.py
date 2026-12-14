"""Run the whole project: clean data, fit and test the demand model, build 2030 scenarios,
solve the dispatch model for 3 representative days, and save results and charts.

    python scripts/download_data.py   # once, about 5 minutes
    python run_all.py
"""
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from src.gbdo import assumptions as A
from src.gbdo import data, dispatch, model, scenarios

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "outputs"
DOCS = ROOT / "docs"
GAS_CASES = {"Low gas (60p/therm)": 60.0, "Central gas (80p/therm)": 80.0, "High gas (120p/therm)": 120.0}
COLOURS = {"ink": "#1f2933", "muted": "#7b8794", "accent": "#0b7a75", "warm": "#c05621", "grid": "#e4e7eb"}


def tidy(ax, title, ylabel):
    ax.set_title(title, loc="left", fontsize=11, color=COLOURS["ink"])
    ax.set_ylabel(ylabel, color=COLOURS["muted"])
    ax.grid(axis="y", color=COLOURS["grid"])
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)


def pick_days(demand: pd.DataFrame, daily: pd.DataFrame) -> dict:
    """Choose 3 real 2025 days that stress the system in different ways."""
    d25 = demand[demand["date"].dt.year == A.TEST_YEAR]
    by_day = d25.groupby("date").agg(wind=("wind_cf", "mean"), solar=("solar_cf", "mean"), n=("period", "count"))
    by_day = by_day[by_day["n"] == 48].join(daily["temp_c"])
    idx = pd.DatetimeIndex(by_day.index)
    winter_weekday = by_day[idx.month.isin([1, 2, 12]) & (idx.day_of_week < 5)]
    cold = winter_weekday[winter_weekday["temp_c"] < winter_weekday["temp_c"].quantile(0.4)]
    summer_sunday = by_day[idx.month.isin([5, 6, 7, 8]) & (idx.day_of_week == 6)]
    return {
        "Cold, still winter weekday": cold["wind"].idxmin(),
        "Windy winter weekday": winter_weekday["wind"].idxmax(),
        "Sunny summer Sunday": summer_sunday["solar"].idxmax(),
    }


def main() -> None:
    OUT.mkdir(exist_ok=True)
    DOCS.mkdir(exist_ok=True)

    # 1. Data
    demand, daily, quality = data.build_processed()
    print("Data:", quality)

    # 2. Demand model, scored on 2025 and, as a second check, on 2026 so far
    fit = model.fit_and_score(daily)
    fit_2026 = model.fit_and_score(daily, train_years=range(2018, 2026), test_year=2026)
    print("2025 test:", fit["scores"])

    # 3. 2030 demand: 2025 half-hours plus each scenario's change
    d25 = demand[demand["date"].dt.year == A.TEST_YEAR].set_index(["date", "period"])
    hdd_daily = (A.HEATING_BASE_C - daily["temp_c"]).clip(lower=0)
    hdd_hh = pd.Series(d25.index.get_level_values("date").map(hdd_daily).astype(float), index=d25.index)
    annual_hdd = float(hdd_daily[hdd_daily.index.year == A.TEST_YEAR].sum())
    base_twh = float(d25["underlying_mw"].sum() * 0.5 / 1e6)
    base_peak = float(d25["underlying_mw"].max() / 1000)

    scenario_rows = []
    profiles_2030 = {}
    for s in A.SCENARIOS:
        ch = scenarios.demand_changes_twh(s)
        hh_2030 = scenarios.add_2030_load(d25["underlying_mw"], ch, hdd_hh, annual_hdd)
        profiles_2030[s] = hh_2030
        scenario_rows.append({
            "scenario": s,
            "demand_2030_twh": round(float(hh_2030.sum() * 0.5 / 1e6), 1),
            "change_twh": round(ch["Total"], 1),
            "peak_2030_gw": round(float(hh_2030.max() / 1000), 1),
            **{f"{k} change (TWh)": round(ch[k], 1) for k in scenarios.DRIVERS + ["Everything else"]},
            "data_centres_2030_twh": round(ch["Data centres 2030 TWh"], 1),
        })

    # 4. Dispatch on 3 representative days, every scenario, 3 gas prices
    days = pick_days(demand, daily)
    demo = {"days": {}, "scenarios": A.SCENARIOS, "gas_cases": list(GAS_CASES)}
    dispatch_rows = []
    for label, date in days.items():
        day = d25.loc[date]
        demo["days"][label] = {"date": str(date.date()), "temp_c": round(float(daily.loc[date, "temp_c"]), 1),
                               "wind_cf": round(float(day["wind_cf"].mean()), 2),
                               "solar_cf": round(float(day["solar_cf"].mean()), 2), "runs": {}}
        for s in A.SCENARIOS:
            supply = scenarios.supply_2030(s)
            demand_2030 = profiles_2030[s].loc[date].to_numpy()
            for gas_label, gas in GAS_CASES.items():
                gens = dispatch.build_generators(supply, day["wind_cf"].to_numpy(), day["solar_cf"].to_numpy(), gas)
                res = dispatch.solve_day(demand_2030, gens, supply)
                p = res["price_gbp_mwh"]
                demo["days"][label]["runs"][f"{s}|{gas_label}"] = {
                    "price": np.round(p, 1).tolist(),
                    "demand_gw": np.round(res["demand_mw"] / 1000, 2).tolist(),
                    "mix_gw": {k: np.round(v / 1000, 2).tolist() for k, v in res["generation_mw"].items()},
                    "storage_discharge_gw": np.round(res["storage_discharge_mw"] / 1000, 2).tolist(),
                    "storage_charge_gw": np.round(res["storage_charge_mw"] / 1000, 2).tolist(),
                    "exports_gw": np.round(res["exports_mw"] / 1000, 2).tolist(),
                }
                dispatch_rows.append({
                    "day": label, "scenario": s, "gas": gas_label,
                    "avg_price": round(float(p.mean()), 1),
                    "demand_weighted_price": round(float((p * res["demand_mw"]).sum() / res["demand_mw"].sum()), 1),
                    "min_price": round(float(p.min()), 1), "max_price": round(float(p.max()), 1),
                    "gas_share_pct": round(100 * float((res["generation_mw"]["Gas CCGT"] + res["generation_mw"]["Gas peakers"]).sum()
                                                       / res["demand_mw"].sum()), 1),
                    "curtailed_gwh": round(res["curtailed_mwh"] / 1000, 1),
                    "unserved_gwh": round(float(res["unserved_mw"].sum() * 0.5 / 1000), 2),
                })

    # 5. Save results
    scores_2026 = fit_2026["scores"]
    results = {
        "data_quality": quality,
        "model_2025_test": {k: v for k, v in fit.items() if k not in ("test_actual", "test_predicted", "model")},
        "model_2026_check": {"train_years": fit_2026["train_years"], "scores": scores_2026},
        "base_2025": {"underlying_twh": round(base_twh, 1), "peak_gw": round(base_peak, 1)},
        "scenarios_2030": scenario_rows,
        "representative_days": {k: str(v.date()) for k, v in days.items()},
        "dispatch": dispatch_rows,
        "marginal_costs_central_gas": {k: round(v, 1) for k, v in {
            "Gas CCGT": A.gas_plant_cost(A.CCGT_EFFICIENCY),
            "Gas peakers": A.gas_plant_cost(A.OCGT_EFFICIENCY, variable_om=5.0)}.items()},
    }
    (OUT / "results.json").write_text(json.dumps(results, indent=2, default=float))
    pd.DataFrame(scenario_rows).to_csv(OUT / "scenarios_2030.csv", index=False)
    pd.DataFrame(dispatch_rows).to_csv(OUT / "dispatch_results.csv", index=False)
    demo["summary"] = {k: results[k] for k in ("model_2025_test", "base_2025", "scenarios_2030", "dispatch")}
    (DOCS / "data.js").write_text("window.GBDO = " + json.dumps(demo, default=float) + ";\n")

    # 6. Charts
    fig, ax = plt.subplots(figsize=(9, 3.4))
    ax.plot(fit["test_actual"].index, fit["test_actual"], color=COLOURS["ink"], lw=1, label="Actual")
    ax.plot(fit["test_predicted"].index, fit["test_predicted"], color=COLOURS["accent"], lw=1, label="Model (never saw 2025)")
    tidy(ax, f"2025 daily demand vs forecast: {fit['scores']['v2_latest_level']['mape_pct']}% average error", "GW")
    ax.legend(frameon=False, fontsize=9)
    fig.tight_layout(); fig.savefig(DOCS / "forecast_2025.png", dpi=150); plt.close(fig)

    fig, ax = plt.subplots(figsize=(5.2, 3.4))
    ax.scatter(daily["temp_c"], daily["demand_gw"], s=3, color=COLOURS["accent"], alpha=0.35)
    tidy(ax, "Colder days, higher demand (2018 to 2026)", "Average demand, GW")
    ax.set_xlabel("Population-weighted temperature, °C", color=COLOURS["muted"])
    fig.tight_layout(); fig.savefig(DOCS / "temperature.png", dpi=150); plt.close(fig)

    levels = fit_2026["model"].coef_
    level_names = model.features(daily.iloc[:5], level_years=range(2019, 2026)).columns
    lv = {2018: 0.0, **{int(n.split("_")[1]): c for n, c in zip(level_names, levels) if n.startswith("level_")}}
    fig, ax = plt.subplots(figsize=(5.2, 3.4))
    ax.bar([str(y) for y in lv], list(lv.values()), color=[COLOURS["warm"] if y >= 2024 else COLOURS["muted"] for y in lv])
    tidy(ax, "Weather-adjusted demand bottomed in 2023", "GW vs 2018")
    fig.tight_layout(); fig.savefig(DOCS / "levels.png", dpi=150); plt.close(fig)

    print("Scenarios:", pd.DataFrame(scenario_rows)[["scenario", "demand_2030_twh", "peak_2030_gw"]].to_string(index=False))
    print(pd.DataFrame(dispatch_rows).query("gas == 'Central gas (80p/therm)'")
          [["day", "scenario", "avg_price", "max_price", "gas_share_pct", "curtailed_gwh", "unserved_gwh"]].to_string(index=False))


if __name__ == "__main__":
    main()
