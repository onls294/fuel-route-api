"""Glue: geocode -> (cache) -> one routing call -> stations along the route -> fuel plan."""

import hashlib
import threading
import time

from django.conf import settings
from django.core.cache import cache

from routing.models import FuelStation

from . import osrm
from .corridor import Station, StationGrid, stations_along
from .geo import sample_polyline
from .geocoding import geocode
from .optimizer import Stop, plan_fuel

GEOJSON_MAX_POINTS = 1500  # keep responses light; the full geometry is only used internally

_grid = None
_grid_lock = threading.Lock()


def station_grid():
    """Build the in-memory station index on first use (not at import or app-ready time)."""
    global _grid
    if _grid is None:
        with _grid_lock:
            if _grid is None:
                rows = FuelStation.objects.values_list(
                    'opis_id', 'name', 'address', 'city', 'state', 'price', 'lat', 'lon')
                _grid = StationGrid(Station(i, n, a, c, s, float(p), la, lo) for i, n, a, c, s, p, la, lo in rows)
    return _grid


def reset_station_grid():
    global _grid
    _grid = None


def _cache_key(start, finish):
    raw = f'{start.lat:.5f},{start.lon:.5f}|{finish.lat:.5f},{finish.lon:.5f}|{settings.CORRIDOR_MILES}'
    return 'route:' + hashlib.sha1(raw.encode()).hexdigest()


def _thin(coords, max_points):
    step = max(1, len(coords) // max_points)
    out = coords[::step]
    if out[-1] != coords[-1]:
        out.append(coords[-1])
    return out


def plan_route(start_query, finish_query):
    t0 = time.perf_counter()
    start, finish = geocode(start_query), geocode(finish_query)
    key = _cache_key(start, finish)
    result = cache.get(key)
    cache_hit = result is not None

    if not cache_hit:
        result = _compute(start, finish)
        cache.set(key, result)

    # The cached payload stays location-agnostic; echo this request's own inputs.
    response = dict(result)
    response['start'] = {**result['start'], 'query': start.query}
    response['finish'] = {**result['finish'], 'query': finish.query}
    response['meta'] = {
        'routing_api_calls': 0 if cache_hit else 1,
        'cache_hit': cache_hit,
        'elapsed_ms': round((time.perf_counter() - t0) * 1000, 1),
    }
    return response


def _compute(start, finish):
    max_range, mpg, corridor = settings.VEHICLE_MAX_RANGE_MILES, settings.VEHICLE_MPG, settings.CORRIDOR_MILES

    route = osrm.fetch_route((start.lat, start.lon), (finish.lat, finish.lon))
    samples = sample_polyline(route.coordinates)
    total = samples[-1][2] if samples else 0.0  # our own mileage, consistent with the mile markers
    candidates = stations_along(samples, station_grid(), corridor)

    # Value the starting tank at the station closest to the start (fallback: route average).
    if candidates:
        start_price = candidates[0].station.price
    else:
        start_price = 0.0

    stops = [Stop(c.mile, c.station.price, c) for c in candidates]
    plan = plan_fuel(stops, total, max_range, mpg, start_price)

    fuel_stops = []
    for p in plan.purchases:
        c = p.stop.ref
        s = c.station
        fuel_stops.append({
            'mile_marker': round(c.mile, 1),
            'opis_id': s.id,
            'name': s.name,
            'address': s.address,
            'city': s.city,
            'state': s.state,
            'lat': s.lat,
            'lon': s.lon,
            'off_route_miles': round(c.off_route_miles, 1),
            'price_per_gallon': round(s.price, 3),
            'gallons': round(p.gallons, 2),
            'cost_usd': round(p.cost, 2),
        })

    line = _thin(route.coordinates, GEOJSON_MAX_POINTS)
    features = [{'type': 'Feature', 'properties': {'kind': 'route'},
                 'geometry': {'type': 'LineString', 'coordinates': line}}]
    for kind, loc in (('start', start), ('finish', finish)):
        features.append({'type': 'Feature', 'properties': {'kind': kind, 'name': loc.name},
                         'geometry': {'type': 'Point', 'coordinates': [loc.lon, loc.lat]}})
    for i, fs in enumerate(fuel_stops, 1):
        features.append({'type': 'Feature',
                         'properties': {'kind': 'fuel_stop', 'order': i, **{k: fs[k] for k in (
                             'name', 'city', 'state', 'price_per_gallon', 'gallons', 'cost_usd', 'mile_marker')}},
                         'geometry': {'type': 'Point', 'coordinates': [fs['lon'], fs['lat']]}})

    return {
        'start': {'name': start.name, 'lat': start.lat, 'lon': start.lon},
        'finish': {'name': finish.name, 'lat': finish.lat, 'lon': finish.lon},
        'route': {
            'distance_miles': round(total, 1),
            'duration_hours': round(route.duration_hours, 2),
            'stations_considered': len(candidates),
        },
        'assumptions': {
            'max_range_miles': max_range,
            'mpg': mpg,
            'tank_gallons': max_range / mpg,
            'starts_with_full_tank': True,
            'corridor_miles': corridor,
            'starting_tank_price_per_gallon': round(start_price, 3),
        },
        'fuel_stops': fuel_stops,
        'totals': {
            'fuel_cost_usd': round(plan.cost, 2),
            'gallons_purchased': round(plan.gallons_purchased, 2),
            'gallons_consumed': round(total / mpg, 2),
            'trip_fuel_cost_usd': round(plan.trip_cost, 2),
        },
        'geojson': {'type': 'FeatureCollection', 'features': features},
    }
