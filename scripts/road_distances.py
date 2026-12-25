"""Fetch road distances from each city's delivery point to its restaurants and save them in data/road_km.json.

    python scripts/road_distances.py

Source: the OSRM demo server, which routes on OpenStreetMap roads. It is meant for light use, so this runs once,
with one request per city, and the app reads the saved file: no map service is called while it serves users.
"""

import json
import statistics
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app.rules import distance_km  # noqa: E402

SERVER = "https://router.project-osrm.org"


def fetch(url: str) -> dict:
    request = urllib.request.Request(url, headers={"User-Agent": "twiggy-genie road distances"})
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def build(restaurants: list[dict], get=fetch, pause: float = 1.5) -> dict:
    cities, ratios = {}, []
    for city in sorted({r["city"] for r in restaurants}):
        here = [r for r in restaurants if r["city"] == city]
        # Where an address without coordinates is placed: the centre of the city's restaurants.
        lat = sum(r["lat"] for r in here) / len(here)
        lng = sum(r["lng"] for r in here) / len(here)
        points = ";".join([f"{lng:.6f},{lat:.6f}"] + [f"{r['lng']:.6f},{r['lat']:.6f}" for r in here])
        sources = ";".join(str(i) for i in range(1, len(here) + 1))  # each restaurant, driving to the user
        data = get(f"{SERVER}/table/v1/driving/{points}?sources={sources}&destinations=0&annotations=distance")
        if data.get("code") != "Ok":
            raise SystemExit(f"{city}: the routing server said {data.get('code')} {data.get('message', '')}")
        km = {}
        for r, row in zip(here, data["distances"], strict=True):
            straight = distance_km(lat, lng, r["lat"], r["lng"])
            # No route, or a "road" shorter than a straight line, means the point did not snap to a road properly.
            if row[0] is None or row[0] / 1000 < straight * 0.9:
                print(f"  {r['id']}: no usable route, the typical detour will be used")
                continue
            km[r["id"]] = round(row[0] / 1000, 2)
            if straight > 0.5:
                ratios.append(km[r["id"]] / straight)
        cities[city] = {"lat": round(lat, 6), "lng": round(lng, 6), "km": km}
        print(f"{city}: {len(km)} of {len(here)} restaurants")
        time.sleep(pause)
    return {"source": "OSRM demo server, OpenStreetMap roads", "detour": round(statistics.median(ratios), 3),
            "cities": cities}


if __name__ == "__main__":
    table = build(json.loads((ROOT / "data/restaurants.json").read_text()))
    (ROOT / "data/road_km.json").write_text(json.dumps(table, indent=1) + "\n")
    print(f"Saved data/road_km.json. Roads are typically {table['detour']} times the straight line.")
