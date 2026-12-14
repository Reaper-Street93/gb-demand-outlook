# GB Demand Outlook 2030

How much electricity will Great Britain use in 2030, what is driving the change, and what does that mean for prices on the days that matter most?

**[Live demo](https://reaper-street93.github.io/gb-demand-outlook/)** | **[One-page memo](MEMO.md)**

This project takes 9 years of public half-hourly grid data, builds and tests a demand forecast, adds NESO's 2030 scenarios for electric vehicles, data centres, heating and hydrogen, and runs a linear programming dispatch model to see what sets the price. Everything runs from free, public data in under 10 seconds.

## Headline results
| | |
|---|---|
| Forecast error on 2025 (a year the model never saw) | **2.4%** average daily error, against 3.8% for a "same day last year" baseline |
| Weather-adjusted demand | fell 3.7 GW from 2018 to 2023, then turned upwards |
| 2030 demand vs 2025 (265 TWh) | **+29 to +53 TWh** across 4 NESO scenarios, led by EVs |
| Cold, still winter day in 2030 | gas meets 52% to 74% of demand; price £79 to £90/MWh at 80p/therm gas |
| Windy winter day in 2030 | about 290 GWh of wind switched off in the greenest scenarios; price near zero |

## How it works
1. **Data** ([`data.py`](src/gbdo/data.py)). NESO's half-hourly demand files from 2018 to 2026. The transmission grid cannot see rooftop solar and small wind farms, so their estimated output is added back to get *underlying* demand. Hourly temperatures for 6 cities are weighted by population into one GB temperature.
2. **Demand model** ([`model.py`](src/gbdo/model.py)). A linear regression on heating and cooling degree days, day of week, bank holidays, the Christmas period and season. Trained on 2018 to 2024, scored once on 2025, and checked again on 2026 so far (2.1% error).
3. **2030 scenarios** ([`scenarios.py`](src/gbdo/scenarios.py)). Takes the 2025-to-2030 change for each demand driver from NESO's Future Energy Scenarios 2025 and the 2026 Ten Year Outlook, shapes it by half-hour, and adds it to 2025's actual demand.
4. **Dispatch model** ([`dispatch.py`](src/gbdo/dispatch.py)). A linear programme in PuLP. For each half-hour of a day it chooses generation, storage charging and discharging, and interconnector flows to meet demand at the lowest total cost, within capacity limits, storage limits and losses. The price is the **shadow price** of the supply-equals-demand constraint.
5. **Assumptions** ([`assumptions.py`](src/gbdo/assumptions.py)). Every input in one file, with illustrative ones labelled.

## Two things that went wrong, and what they taught me
- **A silent date bug.** NESO used three date formats over the years (`01-JAN-2018`, `31-Dec-23`, `2025-01-12`). A "guess the format" parser read `2025-01-12` as 1 December, scrambling the first 12 days of every month in 2025 and 2026 without raising an error. I caught it because the cleaned data contained December 2026 dates that could not exist yet. Each format is now parsed explicitly, with a test for that exact case.
- **A model that assumed the past would continue.** Version 1 used a straight-line trend, because demand fell every year from 2018 to 2023. It scored 5.2% on 2025, worse than simply copying last year. Demand had turned. Version 2 gives each year its own level and carries the latest forward (2.4%), and its leftover under-forecast is the signal that demand is still rising.

## Run it
```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python scripts/download_data.py   # about 5 minutes, free public data, no API keys
python run_all.py                 # results in outputs/, charts and demo data in docs/
python -m pytest                  # 16 tests
```

## Tests
16 tests cover the date formats and clock-change days, that the model beats the naive baseline and that temperature adds information, that scenario drivers add up to NESO's totals, and that the dispatch model prices at the marginal plant, prices shortages at the value of lost load, always balances supply and demand, and uses storage to move cheap energy into dear hours.

## Limits
- A single node: no transmission constraints, so real curtailment and constraint costs would be higher.
- Costs are round illustrative numbers. Offshore wind output is scaled from onshore. No plant outages, ramp rates or start-up costs.
- Demand shapes for EVs and heating are stated assumptions, not measured profiles.
- Not investment advice.

## Sources
- NESO Data Portal: Historic Demand Data; Future Energy Scenarios 2025 (ED1, ES1); Ten Year Outlook 2026 (ED1, ES1). Contains data from NESO, licensed under the NESO Open Data Licence.
- Open-Meteo Historical Weather API (ERA5 reanalysis), CC BY 4.0.

Built by Sebastian Barclay with Python and Claude Code. MIT licence.
