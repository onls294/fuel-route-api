"""Cheapest refuelling plan along a fixed route.

Classic greedy for a fixed path with a bounded tank and linear prices. At each stop:

1. If a cheaper station is reachable on the current range, buy only enough to get to
   the first such station.
2. Otherwise, if the destination is reachable, buy only enough to get there.
3. Otherwise fill the tank and drive to the cheapest station within range.

With no detours and `tolerance=0` this is optimal (checked against an exact DP in the
tests): fuel bought here is never dearer than fuel we could buy later, and we never carry
fuel past a cheaper station.

Two practical refinements:
- Detours: a station `detour` miles off the route costs that distance to reach it and
  the same to get back on the route; every leg includes them, so the tank never runs
  dry on the way to a station.
- `tolerance` (USD/gal): a station only counts as "cheaper" if it saves more than that,
  and among near-equal prices the farthest is preferred. This avoids stops for pennies;
  the extra cost is at most about `tolerance` per gallon bought.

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
    detour: float = 0.0  # one-way miles between the route and the station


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
    miles_driven: float = 0.0  # route miles plus detours to the stations visited


def plan_fuel(stops, total_miles, max_range, mpg, start_price, tolerance=0.0):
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
        miles_total = miles
        while miles > EPS:
            lot = tank[0]
            used = min(lot[0], miles)
            plan.trip_cost += used / mpg * lot[1]
            lot[0] -= used
            miles -= used
            if lot[0] <= EPS:
                tank.popleft()
        plan.miles_driven += miles_total

    def fuel():
        return sum(lot[0] for lot in tank)

    pos, price, here_detour, current, i = 0.0, 0.0, 0.0, None, 0  # start: free, full tank

    def leg(k):  # miles from where we are to station k (back to the route, along it, off to k)
        return here_detour + stations[k].mile - pos + stations[k].detour

    while True:
        reachable = []  # indices of stations ahead within one full tank
        j = i
        while j < len(stations) and stations[j].mile - pos <= max_range + EPS:
            if leg(j) <= max_range + EPS:
                reachable.append(j)
            j += 1
        cheaper = next((k for k in reachable if stations[k].price < price - tolerance), None)
        to_finish = here_detour + total_miles - pos

        if cheaper is not None:
            target = cheaper
            if current is not None:
                buy(current, leg(target) - fuel())
        elif to_finish <= max_range + EPS:
            if current is not None:
                buy(current, to_finish - fuel())
            drive(to_finish)
            return plan
        elif reachable:
            if current is not None:
                buy(current, max_range - fuel())
            # cheapest in range; among prices within `tolerance` of it, the farthest (fewer stops)
            low = min(stations[k].price for k in reachable)
            target = max((k for k in reachable if stations[k].price <= low + tolerance),
                         key=lambda k: stations[k].mile)
        else:
            raise RangeGapError(pos, stations[i].mile if i < len(stations) else None)

        drive(leg(target))
        current = stations[target]
        pos, price, here_detour, i = current.mile, current.price, current.detour, target + 1
