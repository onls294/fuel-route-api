"""Resolve a (state, city name) to a Census place.

Rule when one name matches several places in the same state: an incorporated
Census *place* beats a county subdivision, and among equals the larger land area wins.
"""

import difflib
from collections import defaultdict
from dataclasses import dataclass

from .normalize import basic

FUZZY_CUTOFF = 0.9


@dataclass(frozen=True)
class PlaceRecord:
    state: str
    key: str
    name: str
    lat: float
    lon: float
    source: str  # 'place' | 'cousub'
    land_area: int
    alias: bool = False  # key derived by dropping a trailing "city"; loses to any real name

    def rank(self):
        return (not self.alias, self.source == 'place', self.land_area)


class PlaceIndex:
    """In-memory (state, key) -> best PlaceRecord, with a per-state fuzzy fallback."""

    def __init__(self, records):
        self._best = {}
        self._keys_by_state = defaultdict(list)
        for rec in records:
            k = (rec.state, rec.key)
            current = self._best.get(k)
            if current is None:
                self._keys_by_state[rec.state].append(rec.key)
            if current is None or rec.rank() > current.rank():
                self._best[k] = rec

    def __len__(self):
        return len(self._best)

    def records(self):
        return self._best.values()

    def lookup(self, state: str, city: str):
        """Return (PlaceRecord, 'exact'|'fuzzy') or (None, None)."""
        key = basic(city)
        rec = self._best.get((state, key))
        if rec:
            return rec, 'exact'
        close = difflib.get_close_matches(key, self._keys_by_state.get(state, []), n=1, cutoff=FUZZY_CUTOFF)
        if close:
            return self._best[(state, close[0])], 'fuzzy'
        return None, None
