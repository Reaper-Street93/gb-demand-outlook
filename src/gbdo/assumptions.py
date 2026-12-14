"""Every assumption in one place, so it can be challenged and changed.

Numbers marked ILLUSTRATIVE are round figures chosen for a teaching model, not a house view.
"""

# --- Weather -----------------------------------------------------------------
# Rough, rounded urban-area populations (millions) used to weight city temperatures.
CITY_WEIGHTS = {
    "london": 9.0,
    "birmingham": 2.9,
    "manchester": 2.8,
    "leeds": 1.9,
    "glasgow": 1.0,
    "bristol": 0.7,
}
HEATING_BASE_C = 15.5  # standard UK heating degree-day base temperature
COOLING_BASE_C = 18.0

# --- Demand model --------------------------------------------------------------
TRAIN_YEARS = range(2018, 2025)  # fit on 2018 to 2024
TEST_YEAR = 2025                 # score once on 2025, a year the model never saw
COVID_PERIODS = [("2020-03-23", "2020-07-03"), ("2021-01-05", "2021-03-28")]

# --- 2030 demand scenarios ----------------------------------------------------
# Demand drivers we add on top of 2025, read from NESO's FES 2025 (ED1) and 2026 Ten Year Outlook.
SCENARIOS = ["Ten Year Outlook", "Holistic Transition", "Electric Engagement", "Falling Behind"]

# Half-hourly shapes (48 values, must average to 1). Simple, stated shapes, not measured ones.
# EVs: mostly overnight home charging with an evening bump. Data centres: flat. Electrolysis: flat.
EV_SHAPE_WEIGHTS = [1.6] * 12 + [0.9] * 20 + [1.3] * 6 + [1.1] * 6 + [1.4] * 4
# Heat pumps: follow daily heating need, with morning and early-evening peaks.
HEAT_SHAPE_WEIGHTS = [0.8] * 10 + [1.4] * 8 + [0.9] * 16 + [1.3] * 10 + [0.9] * 4

# --- 2030 supply (GW) for the dispatch model ------------------------------------------------
# Read from NESO FES 2025 ES1 (Holistic Transition, 2030) in scenarios.py; storage hours below.
BATTERY_HOURS = 2.0        # ILLUSTRATIVE average battery duration
LDES_HOURS = 8.0           # ILLUSTRATIVE pumped hydro and other long-duration storage
BATTERY_EFFICIENCY = 0.88  # round trip
LDES_EFFICIENCY = 0.75
OFFSHORE_WIND_UPLIFT = 1.35  # offshore capacity factor = onshore x 1.35, capped at 0.95 (ILLUSTRATIVE)
HYDRO_AVAILABILITY = 0.35
NUCLEAR_AVAILABILITY = 0.85
INTERCONNECTOR_GW = 11.7     # FES 2025, 2030

# --- Costs (GBP per MWh of electricity) ---------------------------------------------------------
GAS_PENCE_PER_THERM = 80.0      # ILLUSTRATIVE central case; sensitivities in run_all.py
CARBON_GBP_PER_TONNE = 60.0     # ILLUSTRATIVE: UK ETS plus Carbon Price Support, rounded
GAS_TCO2_PER_MWH_THERMAL = 0.184
CCGT_EFFICIENCY = 0.54
OCGT_EFFICIENCY = 0.38
KWH_PER_THERM = 29.3071

NUCLEAR_COST = 10.0
BIOMASS_COST = 90.0             # ILLUSTRATIVE fuel cost of wood pellet plants
RENEWABLE_COST = 0.0
IMPORT_PREMIUM = 10.0           # ILLUSTRATIVE: imports cost GB gas plant cost + this
EXPORT_PRICE = 20.0             # ILLUSTRATIVE value of surplus power sold to Europe
VALUE_OF_LOST_LOAD = 6000.0     # cost of demand left unserved, so the model never "cheats"
STORAGE_CYCLING_COST = 2.0     # ILLUSTRATIVE wear cost per MWh charged or discharged


def gas_plant_cost(efficiency: float, gas_pence_per_therm: float = GAS_PENCE_PER_THERM,
                   carbon: float = CARBON_GBP_PER_TONNE, variable_om: float = 3.0) -> float:
    """Short-run cost of a gas plant in GBP/MWh: fuel + carbon + running costs."""
    gas_gbp_per_mwh_thermal = gas_pence_per_therm / 100 / KWH_PER_THERM * 1000
    fuel = gas_gbp_per_mwh_thermal / efficiency
    co2 = GAS_TCO2_PER_MWH_THERMAL / efficiency * carbon
    return fuel + co2 + variable_om
