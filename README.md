# Fuel Route API

[![tests](https://github.com/onls294/fuel-route-api/actions/workflows/tests.yml/badge.svg)](https://github.com/onls294/fuel-route-api/actions/workflows/tests.yml)

A Django API that takes a start and a finish inside the USA and returns the driving route, the
**cheapest places to refuel** along it (500-mile range, 10 mpg) and the **total fuel cost**, plus a map.

**New York → Los Angeles is planned in about 2 s, with 1 call to the routing API and 9 fuel stops that cost $724.26:
$85.35 (10.5%) less than a driver who ignores prices and simply fills up at the farthest station in range.**
([how this was measured](#savings-vs-a-price-blind-driver))

**Live demo:** <https://fuel-route-api-98xf.onrender.com> (free instance: after 15 minutes idle, the first request takes about a
minute to wake it up). Try the API:
[New York → Los Angeles](https://fuel-route-api-98xf.onrender.com/api/v1/route/?start=New%20York,%20NY&finish=Los%20Angeles,%20CA).

![Map of the New York → Los Angeles plan: the route, 9 fuel stops and a stop's popup with price, gallons and cost](docs/map-new-york-los-angeles.jpg)

- **One call to the routing API per route** (OSRM), and none for repeated routes, which are served from a cache.
- **No geocoding API at all.** Fuel stations and cities are located offline from the US Census Gazetteer.
- Fuel stops come from a greedy algorithm that is optimal for this problem; the tests check it against an exact brute-force solution.

```
GET /api/v1/route/?start=New York, NY&finish=Los Angeles, CA
```

## Quick start

Requires Python 3.12+.

```bash
python -m venv .venv
.venv\Scripts\activate            # Windows  (macOS/Linux: source .venv/bin/activate)
pip install -r requirements.txt
python manage.py migrate
python manage.py load_data        # ~20 s, offline: Census places + fuel stations into SQLite
python manage.py runserver
```

Then open:

- API: <http://127.0.0.1:8000/api/v1/route/?start=Chicago,%20IL&finish=Houston,%20TX>
- Map: <http://127.0.0.1:8000/map/?start=Chicago,%20IL&finish=Houston,%20TX>

Run the tests with `python manage.py test routing` (31 tests, no network needed). The Postman collection is
`postman_collection.json`.

## API

`GET /api/v1/route/` takes two parameters:

| Parameter | Format | Example |
|---|---|---|
| `start`, `finish` | `City, ST` or `lat,lon` (within the USA) | `Chicago, IL`, `41.8781,-87.6298` |

An abridged response (New York → Los Angeles, served from cache):

```json
{
  "start": {
    "name": "New York, NY",
    "lat": 40.6627,
    "lon": -73.9387,
    "query": "New York, NY"
  },
  "finish": {
    "name": "Los Angeles, CA",
    "lat": 34.0194,
    "lon": -118.4108,
    "query": "Los Angeles, CA"
  },
  "route": {
    "distance_miles": 2806.2,
    "duration_hours": 50.31,
    "stations_considered": 208
  },
  "assumptions": {
    "max_range_miles": 500.0,
    "mpg": 10.0,
    "tank_gallons": 50.0,
    "starts_with_full_tank": true,
    "corridor_miles": 10.0,
    "price_tolerance_per_gallon": 0.1,
    "detours_counted": true,
    "starting_tank_price_per_gallon": 3.759
  },
  "fuel_stops": [
    "... 9 stops; the 2nd one:",
    {
      "mile_marker": 863.3,
      "opis_id": 72501,
      "name": "QUIKTRIP #7203",
      "address": "I-80, EXIT 75 &SR-251",
      "city": "Peru",
      "state": "IL",
      "lat": 41.357929,
      "lon": -89.13939,
      "off_route_miles": 0.7,
      "price_per_gallon": 3.095,
      "gallons": 10.02,
      "cost_usd": 31.02
    }
  ],
  "totals": {
    "total_fuel_cost_usd": 724.26,
    "gallons_purchased": 236.8,
    "miles_driven_incl_detours": 2868.0,
    "gallons_burned": 286.8,
    "fuel_burned_value_usd": 912.21
  },
  "geojson": {
    "type": "FeatureCollection",
    "features": [
      "route LineString",
      "start",
      "finish",
      "fuel stops"
    ]
  },
  "map_url": "http://127.0.0.1:8000/map/?start=New+York%2C+NY&finish=Los+Angeles%2C+CA",
  "meta": {
    "routing_api_calls": 0,
    "cache_hit": true,
    "elapsed_ms": 5.8,
    "routing_api_ms": 0.0,
    "compute_ms": 0.0
  }
}
```

- `totals.total_fuel_cost_usd` is **the money spent on fuel during the trip**. It is the sum of `fuel_stops[].cost_usd`.
- `totals.fuel_burned_value_usd` also counts the fuel burned from the starting tank (valued at the station nearest
  the start). Short trips cost $0 at the pump, so this number shows the real cost.
- `geojson` can be pasted into <https://geojson.io>. `map_url` opens the same result on a Leaflet map.

Errors come back as `{"error": {"code", "message"}}`:

| Status | `code` | When |
|---|---|---|
| 400 | `invalid_request` / `invalid_location` | missing parameter, malformed input, a non-US state, or coordinates with no US town within 25 mi |
| 404 | `location_not_found` | the city is not in the Census Gazetteer |
| 422 | `no_route` / `unreachable` | no drivable route (e.g. Hawaii), or a stretch longer than 500 mi with no station |
| 502 / 504 | `routing_unavailable` | OSRM failed or timed out (10 s) |

## Design decisions

- **A greedy plan, proven against an exact one.** With a fixed route, a bounded tank and linear prices, "never buy fuel that a
  cheaper station ahead could supply" is optimal. Rather than trust the argument, the tests compare it with an exact
  dynamic-programming solution on 300 random routes ([details](#the-fuel-algorithm)).
- **No geocoding API.** The price list has city names but no coordinates. Geocoding 6,700 stations through a free API would
  be slow, rate-limited and different on every setup, so stations and cities are located offline from the US Census
  Gazetteer (97.4% of US stations). The cost is precision: a station sits at its city's point, not at its exit.
- **One routing call per route, cached.** The full route geometry comes from a single OSRM request; everything else (the
  corridor search and the plan) runs in memory, and a repeated route is served from the cache without calling OSRM at all.

## How it works

```
start, finish ──► geocode (Census places in SQLite, 0 API calls)
              ──► cache? ──yes──► response (ms)
              ──► OSRM /route: 1 call, full GeoJSON geometry
              ──► sample the route every ~1 mi ──► stations within 10 mi (in-memory grid index)
              ──► greedy fuel plan ──► JSON + GeoJSON
```

| File | Responsibility |
|---|---|
| `routing/management/commands/load_data.py` | Loads Census places and the fuel CSV, and locates each station (offline). |
| `routing/services/geocoding.py` | Turns `"City, ST"` or `"lat,lon"` into coordinates; rejects non-US input. |
| `routing/services/osrm.py` | **The only code that calls the routing API.** |
| `routing/services/corridor.py` | Grid index of stations and the stations along a route, each with its mile marker. |
| `routing/services/optimizer.py` | The fuel-stop algorithm: pure Python, no Django. |
| `routing/services/planner.py` | Ties everything together and handles caching and timings. |
| `routing/views.py` | The DRF view, the error mapping and the map page. |

### The fuel algorithm

The tank holds 50 gal (500 mi ÷ 10 mpg) and the truck **leaves with it full**. At each station:

1. If a **cheaper** station is within range, buy just enough to reach the first one.
2. Otherwise, if the destination is within range, buy just enough to get there.
3. Otherwise, **fill up** and drive to the cheapest station within range.

With linear prices on a fixed route this is optimal: fuel is never bought where a cheaper station
ahead could have supplied it. `test_optimizer.py` checks this against an exact dynamic-programming solution on 300 random routes.

Two practical refinements:

- **Detours count.** A station 6 mi off the highway costs 12 mi of fuel (there and back). Those miles are part of every leg,
  so the plan never arrives at a station with an empty tank.
- **Price tolerance: $0.10/gal.** A stop only counts as cheaper if it saves more than 10¢/gal. On NY→LA this cuts the plan from
  15 stops (the smallest buys 1.45 gal) to 9 stops (smallest 10 gal) for $0.89 more ($723.37 → $724.26). The setting is
  `PRICE_TOLERANCE_PER_GALLON`.

### Data

- **Fuel prices:** `data/fuel-prices.csv`, a snapshot of OPIS truck-stop prices. It has 8,151 rows but only 6,738 unique OPIS truck stops, because many stops appear several
  times with different prices; those prices are **averaged**. 112 Canadian stops are dropped.
- **Locations:** the CSV has no coordinates, so each station is placed at its city's point in the
  [2024 US Census Gazetteer](https://www.census.gov/geographies/reference-files/time-series/geo/gazetteer-files.html)
  (places, then county subdivisions, then a strict fuzzy match). **6,454 of 6,626 US stations are located (97.4%).** The rest
  are small unincorporated communities that the Census does not list. The Gazetteer files ship in `data/`, so setup is offline.

## Measured performance

Measured on 17 Dec 2026 against the public OSRM server, on a dev laptop with a freshly started `runserver`, one request
per route in this order, then the same request again. Times are `meta.elapsed_ms` (`routing_api_ms` + `compute_ms`).

| Route | Miles | Stops | Fuel cost | First request (OSRM + compute) | Cached |
|---|---|---|---|---|---|
| New York, NY → Los Angeles, CA | 2,806 | 9 | $724.26 | 2,076 ms (1,881 + 186*) | 5 ms |
| Seattle, WA → Miami, FL | 3,324 | 11 | $859.18 | 750 ms (598 + 142) | 5 ms |
| Chicago, IL → Houston, TX | 1,084 | 2 | $173.21 | 426 ms (379 + 41) | 6 ms |
| Denver, CO → Salt Lake City, UT | 523 | 1 | $7.38 | 399 ms (374 + 17) | 6 ms |
| Chicago, IL → St. Louis, MO | 294 | 0 | $0.00 | 393 ms (371 + 17) | 7 ms |

\* The first request after startup also builds the in-memory station index.

Most of the time goes to the public OSRM server. The application's own work takes about 15-190 ms. The route OSRM returns
can change over time (Seattle → Miami was 3,301 mi and 10 stops on 6 Dec), so figures can drift slightly.

## Savings vs. a price-blind driver

`python manage.py benchmark` plans each route twice on the same stations, range and detour rules (one OSRM call per route):
the optimized plan, and a **price-blind driver** that drives to the farthest station it can reach, fills up, and at the last
stop buys just enough to finish. Both start with a full tank, so the pump costs compare directly.

| Route | Optimized: stops / cost | Price-blind: stops / cost | Saved |
|---|---|---|---|
| New York, NY → Los Angeles, CA | 9 / $724.26 | 6 / $809.61 | **$85.35 (10.5%)** |
| Seattle, WA → Miami, FL | 11 / $859.18 | 6 / $908.69 | $49.50 (5.4%) |
| Chicago, IL → Houston, TX | 2 / $173.21 | 2 / $175.94 | $2.73 (1.6%) |
| Denver, CO → Salt Lake City, UT | 1 / $7.38 | 1 / $11.38 | $4.00 (35.2%) |
| Chicago, IL → St. Louis, MO | 0 / $0.00 | 0 / $0.00 | — (no stop needed) |

Measured on 17 Dec 2026, same laptop and OSRM server. The savings grow with the number of stops: on short routes
there is little to choose, so the percentage on Denver → Salt Lake City is large but only $4. The optimized plan makes
more stops because it buys less where fuel is dear.

## Assumptions and known limits

- **The truck leaves with a full tank**, and the destination is reached with whatever fuel is needed, not with a full tank.
- **Station coordinates are city points, not exit-level coordinates.** Each station is placed at its city's Census point,
  so the detour distances are estimates. The corridor (10 mi) is wide enough to absorb that.
- A station's position along the route is its nearest route point. A route that passes the same city twice could pin a
  station to the wrong pass. This is rare, but possible.
- Coordinates count as "in the USA" when a US town is within 25 mi. A point just across the border (e.g. Tijuana) can pass.
- Routes through Canada (e.g. Detroit→Buffalo) can find no stations on the Canadian part, because those stations were dropped.
- The cache is per process (`LocMemCache`). With several workers, use Redis or Memcached through Django's `CACHES`.
- The public OSRM demo server has no SLA. Point `OSRM_BASE_URL` at your own OSRM instance in production.

## Deploy (Render, free plan)

A single web service, no database server: SQLite is built during the build step and shipped with the service.

| Setting | Value |
|---|---|
| Build command | `pip install -r requirements.txt && python manage.py collectstatic --noinput && python manage.py migrate && python manage.py load_data` |
| Start command | `gunicorn config.wsgi --workers 1` (one worker, so the in-process cache is shared) |
| Environment | `DJANGO_DEBUG=0`, `DJANGO_SECRET_KEY` (generated), `DJANGO_ALLOWED_HOSTS=<your-service>.onrender.com` |

Static files (the DRF browsable API) are served by WhiteNoise. `/` redirects to an example map.

## Configuration (environment variables)

| Variable | Default |
|---|---|
| `DJANGO_SECRET_KEY` | dev-only key (set it in production) |
| `DJANGO_DEBUG` | `1` |
| `DJANGO_ALLOWED_HOSTS` | `localhost,127.0.0.1` |
| `OSRM_BASE_URL` | `https://router.project-osrm.org` |
| `OSRM_TIMEOUT_SECONDS` | `10` |
| `CORRIDOR_MILES` | `10` |
| `PRICE_TOLERANCE_PER_GALLON` | `0.10` |
| `ROUTE_CACHE_SECONDS` | `86400` |

Started as a take-home exercise for a backend role; now maintained as a personal project.

Stack: Django 6.1.4, Django REST Framework 3.18.3, requests, SQLite. Map: Leaflet + OpenStreetMap tiles.
