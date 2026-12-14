"""Download the public data this project uses.

Sources (all free, no API key):
- NESO Historic Demand Data: half-hourly GB demand, embedded wind and solar, 2018 onwards.
- NESO Future Energy Scenarios 2025 (ED1 demand, ES1 supply) and the 2026 Ten Year Outlook.
- Open-Meteo historical weather archive: hourly 2 m air temperature for 6 GB cities.

Run from the repo root:  python scripts/download_data.py
"""
import json
import time
import urllib.request
from pathlib import Path

RAW = Path(__file__).resolve().parents[1] / "data" / "raw"
NESO_API = "https://api.neso.energy/api/3/action/package_show?id="

DEMAND_YEARS = range(2018, 2027)
FES_FILES = {
    "fes-electricity-demand-summary-data-table-ed1": ["fes2025_ed1", "10yo2026_ed1"],
    "future-energy-scenario-electricity-supply-data-table-es1": ["fes2025_es1", "10yo2026_es1"],
}
# Biggest GB cities, used for a population-weighted temperature (weights in assumptions.py).
CITIES = {
    "london": (51.5074, -0.1278),
    "birmingham": (52.4862, -1.8904),
    "manchester": (53.4808, -2.2426),
    "leeds": (53.8008, -1.5491),
    "glasgow": (55.8642, -4.2518),
    "bristol": (51.4545, -2.5879),
}
WEATHER_START, WEATHER_END = "2018-01-01", "2026-12-10"


def get(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "gb-demand-outlook (portfolio project)"})
    with urllib.request.urlopen(req, timeout=180) as resp:  # follows NESO's redirect to file storage
        return resp.read()


def resources(package_id: str) -> list:
    return json.loads(get(NESO_API + package_id))["result"]["resources"]


def main() -> None:
    RAW.mkdir(parents=True, exist_ok=True)
    (RAW / "weather").mkdir(exist_ok=True)

    for res in resources("historic-demand-data"):
        name = res["name"]
        if name.startswith("Historic Demand Data") and int(name.split()[-1]) in DEMAND_YEARS:
            year = name.split()[-1]
            (RAW / f"demand_{year}.csv").write_bytes(get(res["url"]))
            print("demand", year)

    for package_id, prefixes in FES_FILES.items():
        for res in resources(package_id):
            filename = res["url"].rsplit("/", 1)[-1]
            if filename.endswith(".csv") and any(filename.startswith(p) for p in prefixes):
                (RAW / filename).write_bytes(get(res["url"]))
                print("FES", filename)

    for city, (lat, lon) in CITIES.items():
        url = (
            "https://archive-api.open-meteo.com/v1/archive"
            f"?latitude={lat}&longitude={lon}&start_date={WEATHER_START}&end_date={WEATHER_END}"
            "&hourly=temperature_2m&timezone=UTC"
        )
        (RAW / "weather" / f"{city}.json").write_bytes(get(url))
        print("weather", city)
        time.sleep(30)  # Open-Meteo's free tier limits requests per minute


if __name__ == "__main__":
    main()
