import numpy as np
import pytest

from src.gbdo.dispatch import Generator, solve_day

NO_STORAGE = {"battery_gw": 0, "battery_gwh": 0, "ldes_gw": 0, "ldes_gwh": 0, "interconnectors": 0}


def two_plants(n):
    return [Generator("Cheap", 600, 10.0, np.ones(n)), Generator("Dear", 1000, 50.0, np.ones(n))]


def test_price_equals_the_cost_of_the_marginal_plant():
    res = solve_day(np.array([500.0, 1000.0]), two_plants(2), NO_STORAGE)
    assert res["price_gbp_mwh"] == pytest.approx([10.0, 50.0])


def test_shortage_is_priced_at_the_value_of_lost_load():
    res = solve_day(np.array([1700.0]), two_plants(1), NO_STORAGE)
    assert res["unserved_mw"][0] == pytest.approx(100.0)
    assert res["price_gbp_mwh"][0] == pytest.approx(6000.0)


def test_supply_always_equals_demand():
    demand = np.array([500.0, 900.0, 1500.0, 800.0])
    storage = dict(NO_STORAGE, battery_gw=0.3, battery_gwh=0.6)
    res = solve_day(demand, two_plants(4), storage)
    supply = sum(res["generation_mw"].values()) + res["storage_discharge_mw"] + res["unserved_mw"]
    use = demand + res["storage_charge_mw"] + res["exports_mw"]
    assert supply == pytest.approx(use)


def test_storage_moves_cheap_energy_into_dear_hours():
    demand = np.array([500.0, 1700.0])
    storage = dict(NO_STORAGE, battery_gw=0.2, battery_gwh=0.4)
    res = solve_day(demand, two_plants(2), storage)
    assert res["storage_charge_mw"][0] > 0 and res["storage_discharge_mw"][1] > 0
    assert res["unserved_mw"].sum() == pytest.approx(0.0)
