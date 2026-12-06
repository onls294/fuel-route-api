"""The only place that talks to the routing API (OSRM): one HTTP call per route."""

from dataclasses import dataclass

import requests
from django.conf import settings

METERS_PER_MILE = 1609.344
_session = requests.Session()  # keep-alive between requests
_session.headers['User-Agent'] = 'spotter-fuel-route-api/1.0'


class RoutingError(Exception):
    """The routing API failed or timed out (maps to 502/504)."""

    def __init__(self, message, timeout=False):
        super().__init__(message)
        self.timeout = timeout


class NoRouteFound(Exception):
    """The routing API answered, but there is no drivable route (maps to 422)."""


@dataclass(frozen=True)
class Route:
    distance_miles: float
    duration_hours: float
    coordinates: list  # [[lon, lat], ...] full-resolution GeoJSON geometry


def fetch_route(start, finish):
    """`start` / `finish` are (lat, lon). Returns a Route."""
    coords = f'{start[1]:.6f},{start[0]:.6f};{finish[1]:.6f},{finish[0]:.6f}'
    url = f'{settings.OSRM_BASE_URL}/route/v1/driving/{coords}'
    params = {'overview': 'full', 'geometries': 'geojson', 'alternatives': 'false', 'steps': 'false'}
    try:
        resp = _session.get(url, params=params, timeout=settings.OSRM_TIMEOUT_SECONDS)
    except requests.Timeout as exc:
        raise RoutingError('Routing service timed out.', timeout=True) from exc
    except requests.RequestException as exc:
        raise RoutingError(f'Routing service unreachable: {exc.__class__.__name__}.') from exc

    try:
        body = resp.json()
    except ValueError as exc:
        raise RoutingError(f'Routing service returned HTTP {resp.status_code} without JSON.') from exc

    code = body.get('code')
    if code in ('NoRoute', 'NoSegment'):
        raise NoRouteFound(body.get('message') or 'No drivable route between these points.')
    if resp.status_code != 200 or code != 'Ok' or not body.get('routes'):
        raise RoutingError(f'Routing service error: HTTP {resp.status_code}, code {code!r}.')

    route = body['routes'][0]
    return Route(
        distance_miles=route['distance'] / METERS_PER_MILE,
        duration_hours=route['duration'] / 3600,
        coordinates=route['geometry']['coordinates'],
    )
