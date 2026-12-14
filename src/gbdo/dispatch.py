"""A one-day GB dispatch model, written as a linear programme (PuLP, solved with the free CBC solver).

Question it answers: given demand, wind and sun for each half-hour, which plants should run to
meet demand at the lowest total cost, and what does that imply for the price?

Decision variables (per half-hour t):
    gen[g, t]       output of each generator type g (MW)
    charge[s, t]    power into storage s (MW), discharge[s, t] power out (MW)
    soc[s, t]       energy stored (MWh)
    exports[t]      power sold abroad (MW); imports are treated as a generator priced off gas
    unserved[t]     demand left unmet (MW), priced at the value of lost load

Objective: minimise total cost = sum of (cost x energy) over the day.
Constraints:
    1. Balance: supply = demand in every half-hour.
    2. Each generator stays within its capacity x availability (wind and sun from the weather).
    3. Storage: energy stored carries over between half-hours, with losses, within its size,
       and the day wraps around so storage ends where it started.
    4. Interconnector flows stay within cable capacity.

The price: the "shadow price" (dual value) of the balance constraint is the cost of meeting one
more MWh of demand in that half-hour. That is how fundamental power models derive prices, and
here it equals the running cost of the most expensive plant needed (the marginal unit).
"""
from dataclasses import dataclass

import numpy as np
import pulp

from . import assumptions as A

DT = 0.5  # hours per settlement period


@dataclass
class Generator:
    name: str
    capacity_mw: float
    cost: float                 # GBP per MWh
    availability: np.ndarray    # 0 to 1 for each half-hour


def build_generators(supply: dict, wind_cf: np.ndarray, solar_cf: np.ndarray,
                     gas_pence_per_therm: float = A.GAS_PENCE_PER_THERM) -> list[Generator]:
    n = len(wind_cf)
    ones = np.ones(n)
    ccgt_cost = A.gas_plant_cost(A.CCGT_EFFICIENCY, gas_pence_per_therm)
    offshore_cf = np.minimum(wind_cf * A.OFFSHORE_WIND_UPLIFT, 0.95)
    return [
        # Tiny cost differences only decide which renewable is turned down first in a surplus.
        Generator("Solar", supply["solar"] * 1000, A.RENEWABLE_COST + 0.2, solar_cf),
        Generator("Onshore wind", supply["onshore_wind"] * 1000, A.RENEWABLE_COST + 0.1, wind_cf),
        Generator("Offshore wind", supply["offshore_wind"] * 1000, A.RENEWABLE_COST, offshore_cf),
        Generator("Hydro", supply["hydro"] * 1000, A.RENEWABLE_COST, ones * A.HYDRO_AVAILABILITY),
        Generator("Waste and other", supply["waste_and_other_renewables"] * 1000, 5.0, ones * 0.6),
        Generator("Nuclear", supply["nuclear"] * 1000, A.NUCLEAR_COST, ones * A.NUCLEAR_AVAILABILITY),
        Generator("Biomass", supply["biomass"] * 1000, A.BIOMASS_COST, ones * 0.9),
        Generator("Gas CCGT", supply["ccgt"] * 1000, ccgt_cost, ones * 0.9),
        # Europe's prices are also set by gas much of the time, so imports cost a little more than GB gas.
        Generator("Imports", supply["interconnectors"] * 1000, ccgt_cost + A.IMPORT_PREMIUM, ones),
        Generator("Gas peakers", supply["peakers"] * 1000,
                  A.gas_plant_cost(A.OCGT_EFFICIENCY, gas_pence_per_therm, variable_om=5.0), ones * 0.9),
    ]


def solve_day(demand_mw: np.ndarray, generators: list[Generator], supply: dict) -> dict:
    T = range(len(demand_mw))
    prob = pulp.LpProblem("gb_dispatch", pulp.LpMinimize)

    gen = {(g.name, t): pulp.LpVariable(f"gen_{i}_{t}", lowBound=0, upBound=float(g.capacity_mw * g.availability[t]))
           for i, g in enumerate(generators) for t in T}
    storage = {
        "Battery": (supply["battery_gw"] * 1000, supply["battery_gwh"] * 1000, A.BATTERY_EFFICIENCY),
        "Long-duration storage": (supply["ldes_gw"] * 1000, supply["ldes_gwh"] * 1000, A.LDES_EFFICIENCY),
    }
    ch, dis, soc = {}, {}, {}
    for j, (s, (power, energy, _)) in enumerate(storage.items()):
        for t in T:
            ch[s, t] = pulp.LpVariable(f"charge_{j}_{t}", lowBound=0, upBound=power)
            dis[s, t] = pulp.LpVariable(f"discharge_{j}_{t}", lowBound=0, upBound=power)
            soc[s, t] = pulp.LpVariable(f"soc_{j}_{t}", lowBound=0, upBound=energy)
    ic = supply["interconnectors"] * 1000
    exp = {t: pulp.LpVariable(f"export_{t}", lowBound=0, upBound=ic) for t in T}
    unserved = {t: pulp.LpVariable(f"unserved_{t}", lowBound=0) for t in T}

    # Objective: total cost of the day. A small storage wear cost stops charge and discharge
    # happening in the same half-hour, which would be physically pointless.
    prob += pulp.lpSum(
        DT * (pulp.lpSum(g.cost * gen[g.name, t] for g in generators)
              - A.EXPORT_PRICE * exp[t]
              + A.VALUE_OF_LOST_LOAD * unserved[t]
              + pulp.lpSum(A.STORAGE_CYCLING_COST * (ch[s, t] + dis[s, t]) for s in storage))
        for t in T)

    balance = {}
    for t in T:
        balance[t] = (pulp.lpSum(gen[g.name, t] for g in generators) + unserved[t]
                      + pulp.lpSum(dis[s, t] for s in storage)
                      == float(demand_mw[t]) + exp[t] + pulp.lpSum(ch[s, t] for s in storage))
        prob += balance[t], f"balance_{t}"

    for s, (power, energy, eff) in storage.items():
        one_way = float(np.sqrt(eff))  # losses split evenly between charging and discharging
        for t in T:
            # The day wraps around: the first half-hour follows the last, so storage must end the
            # day where it started and cannot create free energy.
            previous = soc[s, t - 1] if t > 0 else soc[s, len(T) - 1]
            prob += soc[s, t] == previous + DT * (one_way * ch[s, t] - (1 / one_way) * dis[s, t])

    prob.solve(pulp.PULP_CBC_CMD(msg=False))
    if pulp.LpStatus[prob.status] != "Optimal":
        raise RuntimeError(f"Dispatch did not solve: {pulp.LpStatus[prob.status]}")

    price = np.array([prob.constraints[f"balance_{t}"].pi / DT for t in T])
    out = {
        "status": pulp.LpStatus[prob.status],
        "total_cost_gbp": float(pulp.value(prob.objective)),
        "price_gbp_mwh": price,
        "demand_mw": np.asarray(demand_mw, dtype=float),
        "generation_mw": {g.name: np.array([gen[g.name, t].value() for t in T]) for g in generators},
        "storage_discharge_mw": np.array([sum(dis[s, t].value() for s in storage) for t in T]),
        "storage_charge_mw": np.array([sum(ch[s, t].value() for s in storage) for t in T]),
        "exports_mw": np.array([exp[t].value() for t in T]),
        "unserved_mw": np.array([unserved[t].value() for t in T]),
    }
    available = {g.name: g.capacity_mw * g.availability for g in generators}
    renewables = ["Solar", "Onshore wind", "Offshore wind"]
    out["imports_mw"] = out["generation_mw"].get("Imports", np.zeros(len(T)))
    out["curtailed_mwh"] = max(0.0, float(sum(DT * (available[r] - out["generation_mw"][r]).sum()
                                             for r in renewables if r in available)))
    out["marginal_costs"] = {g.name: round(g.cost, 2) for g in generators}
    return out
