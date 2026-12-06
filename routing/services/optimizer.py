"""Cheapest refuelling plan along a fixed route.

Classic greedy for a fixed path with a bounded tank and linear prices. At each stop:

1. If a cheaper station is reachable on the current range, buy only enough to get to
   the first such station.
2. Otherwise, if the destination is reachable, buy only enough to get there.
3. Otherwise fill the tank and drive to the cheapest station within range.

This is optimal: fuel bought here is never more expensive than fuel we could have
bought later, and we never carry fuel past a cheaper station.

The vehicle starts full, modelled as a free station at mile 0. Pure Python, no Django.
"""

from collections import deque
from dataclasses import dataclass, field

EPS = 1e-9


class RangeGapError(Exception):
    """Two consecutive reachable stations are farther apart than the vehicle range."""

    def __init__(self, at_mile, next_station_mile):
        self.at_mile = at_mile
        self.next_station_mile = next_station_mile
        gap = 'the destination' if next_station_mile is None else f'mile {next_station_mile:.1f}'
        super().__init__(f'No fuel station within range after mile {at_mile:.1f} (next: {gap}).')


@dataclass(frozen=True)
class Stop:
    mile: float
    price: float
    ref: object = None  # whatever the caller wants back (a Candidate)


@dataclass
class Purchase:
    stop: Stop
    gallons: float
    cost: float


@dataclass
class FuelPlan:
    purchases: list = field(default_factory=list)
    gallons_purchased: float = 0.0
    cost: float = 0.0
    trip_cost: float = 0.0  # cost of the fuel actually burned, starting tank included (FIFO)


def plan_fuel(stops, total_miles, max_range, mpg, start_price):
    """Return the cheapest FuelPlan from mile 0 to `total_miles`.

    `stops` may be unsorted; stops at or beyond the destination are ignored.
    `start_price` values the starting tank, only for `trip_cost`.
    """
    stations = sorted((s for s in stops if 0 < s.mile < total_miles), key=lambda s: s.mile)
    plan = FuelPlan()
    tank = deque([[max_range, start_price]])  # FIFO lots: [miles of fuel, price per gallon]

    def buy(stop, miles):
        if miles <= EPS:
            return
        gallons = miles / mpg
        cost = gallons * stop.price
        if plan.purchases and plan.purchases[-1].stop is stop:
            plan.purchases[-1].gallons += gallons
            plan.purchases[-1].cost += cost
        else:
            plan.purchases.append(Purchase(stop, gallons, cost))
        plan.gallons_purchased += gallons
        plan.cost += cost
        tank.append([miles, stop.price])

    def drive(miles):
        while miles > EPS:
            lot = tank[0]
            used = min(lot[0], miles)
            plan.trip_cost += used / mpg * lot[1]
            lot[0] -= used
            miles -= used
            if lot[0] <= EPS:
                tank.popleft()

    def fuel():
        return sum(lot[0] for lot in tank)

    pos, price, current, i = 0.0, 0.0, None, 0  # start: free "station" with a full tank
    while True:
        reachable = []  # indices of stations ahead within one full tank
        j = i
        while j < len(stations) and stations[j].mile <= pos + max_range + EPS:
            reachable.append(j)
            j += 1
        cheaper = next((k for k in reachable if stations[k].price < price), None)

        if cheaper is not None:
            target = cheaper
            if current is not None:
                buy(current, stations[target].mile - pos - fuel())
        elif total_miles - pos <= max_range + EPS:
            if current is not None:
                buy(current, total_miles - pos - fuel())
            drive(total_miles - pos)
            return plan
        elif reachable:
            if current is not None:
                buy(current, max_range - fuel())
            # cheapest in range; on a price tie prefer the farthest (fewer stops)
            target = min(reachable, key=lambda k: (stations[k].price, -stations[k].mile))
        else:
            raise RangeGapError(pos, stations[i].mile if i < len(stations) else None)

        drive(stations[target].mile - pos)
        current = stations[target]
        pos, price, i = current.mile, current.price, target + 1
