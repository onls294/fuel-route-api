"""Turn a user's location string into coordinates, without calling any external API.

Accepted: "City, ST" (e.g. "Chicago, IL") or "lat,lon" (e.g. "41.88,-87.63").
"""

import re
from dataclasses import dataclass

from routing.models import Place

from .normalize import US_STATES, basic

_LATLON = re.compile(r'^\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*$')
_CITY_STATE = re.compile(r'^\s*(.+?)\s*,\s*([A-Za-z]{2})\s*$')

# Rough bounding boxes: contiguous US, Alaska, Hawaii.
_US_BOXES = ((24.3, 49.5, -125.0, -66.8), (51.0, 71.6, -180.0, -129.9), (18.8, 22.4, -160.6, -154.7))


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


def in_usa(lat, lon):
    return any(a <= lat <= b and c <= lon <= d for a, b, c, d in _US_BOXES)


def geocode(query: str) -> Location:
    query = (query or '').strip()
    m = _LATLON.match(query)
    if m:
        lat, lon = float(m.group(1)), float(m.group(2))
        if not in_usa(lat, lon):
            raise GeocodingError(f'"{query}" is outside the USA.')
        return Location(query, f'{lat:.5f},{lon:.5f}', lat, lon)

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
