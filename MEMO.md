# GB electricity demand to 2030: what is changing, and what sets the price

**Sebastian Barclay | December 2026 | Personal project, public data, illustrative costs**

## The short version
1. **Demand has stopped falling.** After weather and calendar effects are removed, GB demand fell by 3.7 GW between 2018 and 2023, then turned. 2024 and 2025 were both higher than 2023, and 2026 so far is running above 2025.
2. **2030 brings 29 to 53 TWh more demand than 2025** (265 TWh), an 11% to 20% rise, across NESO's four views. Electric vehicles are the biggest driver in every view (15 to 23 TWh). Data centres are the most uncertain: NESO's own two publications put 2030 data-centre demand at 12.6 TWh and 22.8 TWh.
3. **On a cold, still winter day in 2030, gas still sets the price.** Gas meets 52% to 74% of that day's demand, and the average price lands at £79 to £90/MWh at 80p/therm gas. Moving gas from 60p to 120p/therm moves that day's price by £31 to £37/MWh.
4. **On a windy day, the problem flips.** In the high-renewable views the model has to switch off about 290 GWh of wind in a single day and the price falls to about zero, even with no network limits. Storage, interconnectors and flexible demand decide how much of that energy is wasted.

## How I got there
- **Data:** 155,952 half-hours of NESO demand from January 2018 to November 2026, with embedded wind and solar added back to get underlying demand, and population-weighted temperatures from 6 cities.
- **Forecast test:** a linear regression on temperature, day of week, holidays and season, trained on 2018 to 2024 and scored once on 2025. Average daily error 2.4%, against 3.8% for a "same day last year" baseline. My first version assumed a straight-line decline and scored 5.2%, worse than the baseline, which is how I found that demand had turned.
- **2030 demand:** 2025's half-hourly demand plus each scenario's 2025-to-2030 change, shaped by half-hour (EVs mostly overnight, heating on cold days, data centres flat).
- **Prices:** a linear programme that meets demand at the lowest cost every half-hour of 3 real 2025 days, with each scenario's 2030 capacity, storage and interconnectors. The price is the shadow price of the "supply equals demand" constraint.

## Results at 80p/therm gas (average price, £/MWh)
| Day (real 2025 weather) | Ten Year Outlook | Holistic Transition | Electric Engagement | Falling Behind |
|---|---|---|---|---|
| Cold, still weekday (22 Jan, 3°C, wind 3%) | 81 | 90 | 85 | 79 |
| Windy weekday (9 Dec, wind 74%) | 7 | 0.5 | 0.5 | 7 |
| Sunny summer Sunday (11 May) | 67 | 57 | 55 | 71 |

The cold-day result is the counter-intuitive one: the greener views are dearer on that day, because they retire gas capacity while adding demand, so imports and storage set the price more often. More renewables cut prices on most days, but the price on the hardest days depends on firm capacity and storage keeping pace.

## What I would do next
1. Split GB into zones (Scotland, North England, South) with transfer limits, to see constraint and curtailment costs, which a single-node model cannot show.
2. Run all 365 days, not 3, with plant outages and ramp limits, to get annual average and capture prices.
3. Replace the illustrative cost inputs with forward curves, and test the data-centre range directly, since it is the biggest disagreement in the inputs.

*Limits: single node, no network constraints; round illustrative costs; offshore wind scaled from onshore output; demand shapes are stated, not measured. Not investment advice.*
