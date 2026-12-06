"""Turn a user's location string into coordinates, without calling any external API.

Accepted: "City, ST" (e.g. "Chicago, IL") or "lat,lon" (e.g. "41.88,-87.63").
"""

import re
from dataclasses import dataclass

from routing.models import Place

from .geo import haversine_miles
from .normalize import US_STATES, basic

_LATLON = re.compile(r'^\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*$')
_CITY_STATE = re.compile(r'^\s*(.+?)\s*,\s*([A-Za-z]{2})\s*$')

NEAREST_PLACE_MAX_MILES = 25  # a coordinate counts as "in the USA" if a US town is this close


class GeocodingError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


@dataclass(frozen=True)
class Location:
    query: str
    name: str
    lat: float
    lon: float


def nearest_place(lat, lon, max_miles=NEAREST_PLACE_MAX_MILES):
    """Closest Census place within `max_miles`, or None (bounding-box prefilter, then haversine)."""
    box = max_miles / 35  # degrees; covers max_miles of longitude up to ~50°N
    nearby = Place.objects.filter(lat__range=(lat - box, lat + box), lon__range=(lon - box, lon + box))
    best = min(nearby, key=lambda p: haversine_miles(lat, lon, p.lat, p.lon), default=None)
    if best and haversine_miles(lat, lon, best.lat, best.lon) <= max_miles:
        return best
    return None


def geocode(query: str) -> Location:
    query = (query or '').strip()
    m = _LATLON.match(query)
    if m:
        lat, lon = float(m.group(1)), float(m.group(2))
        place = nearest_place(lat, lon)
        if place is None:
            raise GeocodingError(f'"{query}" is not in the USA (no US town within {NEAREST_PLACE_MAX_MILES} mi).')
        return Location(query, f'near {place.name}, {place.state}', lat, lon)

    m = _CITY_STATE.match(query)
    if not m:
        raise GeocodingError(f'"{query}" is not "City, ST" or "lat,lon".')
    city, state = m.group(1), m.group(2).upper()
    if state not in US_STATES:
        raise GeocodingError(f'"{state}" is not a US state code.')
    place = Place.objects.filter(state=state, key=basic(city)).first()
    if place is None:
        raise GeocodingError(f'City "{city}, {state}" not found.', status=404)
    return Location(query, f'{place.name}, {state}', place.lat, place.lon)
