"""Find the fuel stations that lie along a route.

Stations live in an in-memory grid of 0.25° cells, built lazily on the first request
(never at import time, so `migrate` works on an empty database). For every route
sample we only look at the neighbouring cells, which keeps a coast-to-coast route
in the tens of milliseconds with plain Python.
"""

from dataclasses import dataclass
from math import cos, floor, radians

from .geo import haversine_miles

CELL_DEG = 0.25
MILES_PER_DEG_LAT = 69.0


@dataclass(frozen=True)
class Station:
    id: int
    name: str
    address: str
    city: str
    state: str
    price: float
    lat: float
    lon: float


@dataclass(frozen=True)
class Candidate:
    station: Station
    mile: float          # position along the route of the closest route sample
    off_route_miles: float


class StationGrid:
    def __init__(self, stations):
        self.cells = {}
        self.size = 0
        total_price = 0.0
        for s in stations:
            self.cells.setdefault(self._cell(s.lat, s.lon), []).append(s)
            self.size += 1
            total_price += s.price
        self.average_price = total_price / self.size if self.size else 0.0

    @staticmethod
    def _cell(lat, lon):
        return floor(lat / CELL_DEG), floor(lon / CELL_DEG)

    def near(self, lat, lon, radius_miles):
        """Stations in the cells that can contain points within `radius_miles`."""
        dlat = radius_miles / MILES_PER_DEG_LAT
        dlon = radius_miles / (MILES_PER_DEG_LAT * max(cos(radians(lat)), 0.05))
        r0, c0 = self._cell(lat - dlat, lon - dlon)
        r1, c1 = self._cell(lat + dlat, lon + dlon)
        for r in range(r0, r1 + 1):
            for c in range(c0, c1 + 1):
                yield from self.cells.get((r, c), ())


def stations_along(samples, grid, corridor_miles):
    """Candidates within `corridor_miles` of the route, one per station.

    Each station is pinned to the route sample it is closest to. When several stations
    share the same mile marker (same city point), only the cheapest is kept.
    """
    best = {}
    for lat, lon, mile in samples:
        for s in grid.near(lat, lon, corridor_miles):
            d = haversine_miles(lat, lon, s.lat, s.lon)
            if d <= corridor_miles and (s.id not in best or d < best[s.id].off_route_miles):
                best[s.id] = Candidate(s, mile, d)

    cheapest_at_mile = {}
    for c in best.values():
        key = round(c.mile, 1)
        if key not in cheapest_at_mile or c.station.price < cheapest_at_mile[key].station.price:
            cheapest_at_mile[key] = c
    return sorted(cheapest_at_mile.values(), key=lambda c: c.mile)
