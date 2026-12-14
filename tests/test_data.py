import pandas as pd

from src.gbdo.data import parse_settlement_dates, settlement_to_utc


def test_every_neso_date_format_parses_to_the_right_day():
    raw = pd.Series(["01-JAN-2018", "31-Dec-23", "2025-01-12", "2025-12-01"])
    parsed = parse_settlement_dates(raw)
    assert list(parsed.dt.strftime("%Y-%m-%d")) == ["2018-01-01", "2023-12-31", "2025-01-12", "2025-12-01"]


def test_iso_dates_are_not_read_day_first():
    # The bug this project hit: 2025-01-12 read as 1 December.
    assert parse_settlement_dates(pd.Series(["2025-01-12"])).iloc[0].month == 1


def test_clock_change_days_map_to_correct_utc_times():
    dates = pd.to_datetime(pd.Series(["2025-10-26", "2025-03-30"]))
    # October has 50 periods: period 50 starts at 23:30 GMT. March has 46: period 46 starts 23:30 BST.
    utc = settlement_to_utc(dates, pd.Series([50, 46]))
    assert str(utc.iloc[0]) == "2025-10-26 23:30:00+00:00"
    assert str(utc.iloc[1]) == "2025-03-30 22:30:00+00:00"
