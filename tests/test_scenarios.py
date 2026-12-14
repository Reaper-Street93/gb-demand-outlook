import numpy as np
import pandas as pd
import pytest

from src.gbdo import assumptions as A
from src.gbdo import scenarios


@pytest.mark.parametrize("scenario", A.SCENARIOS)
def test_drivers_add_up_to_the_total_change(scenario):
    ch = scenarios.demand_changes_twh(scenario)
    parts = sum(ch[d] for d in scenarios.DRIVERS) + ch["Everything else"]
    assert parts == pytest.approx(ch["Total"])


def test_shapes_keep_the_annual_energy_unchanged():
    for weights in (A.EV_SHAPE_WEIGHTS, A.HEAT_SHAPE_WEIGHTS):
        assert len(weights) == 48
        assert scenarios.shape(weights).mean() == pytest.approx(1.0)


def test_added_load_matches_the_scenario_energy():
    idx = pd.MultiIndex.from_product([pd.date_range("2025-01-01", periods=365), range(1, 49)], names=["date", "period"])
    base = pd.Series(0.0, index=idx)
    hdd = pd.Series(np.repeat(np.linspace(0, 10, 365), 48), index=idx)
    changes = {"EVs": 10.0, "Data centres": 5.0, "Electric heating": 4.0, "Hydrogen electrolysis": 1.0, "Everything else": 0.0}
    added_twh = scenarios.add_2030_load(base, changes, hdd, annual_hdd=float(hdd.groupby(level=0).first().sum())).sum() * 0.5 / 1e6
    # 20 TWh a year added; the test year is 365 days, so allow for 8,760 vs 8,760 hours exactly.
    assert added_twh == pytest.approx(20.0, rel=0.01)
