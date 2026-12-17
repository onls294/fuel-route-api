"""Compare the optimized fuel plan with a price-blind driver on a few real routes.

    python manage.py benchmark

The price-blind driver uses the same stations, range and detour rules, but ignores prices:
it drives to the farthest station it can reach, fills up, and at the last stop buys just
enough to finish. Both plans start with a full tank, so their pump costs are comparable.
Makes one OSRM call per route.
"""

from django.conf import settings
from django.core.management.base import BaseCommand

from routing.services import osrm
from routing.services.corridor import stations_along
from routing.services.geo import sample_polyline
from routing.services.geocoding import geocode
from routing.services.optimizer import Stop, plan_fuel
from routing.services.planner import station_grid

ROUTES = [
    ('New York, NY', 'Los Angeles, CA'),
    ('Seattle, WA', 'Miami, FL'),
    ('Chicago, IL', 'Houston, TX'),
    ('Denver, CO', 'Salt Lake City, UT'),
    ('Chicago, IL', 'St. Louis, MO'),
]


class Command(BaseCommand):
    help = 'Optimized plan vs. a price-blind driver on a few routes (one OSRM call each).'

    def handle(self, *args, **options):
        max_range, mpg = settings.VEHICLE_MAX_RANGE_MILES, settings.VEHICLE_MPG
        header = f"{'Route':<38}{'Miles':>7}{'Opt stops':>10}{'Opt $':>10}{'Blind stops':>12}{'Blind $':>10}{'Saved $':>10}{'Saved %':>9}"
        self.stdout.write(header)
        for a, b in ROUTES:
            start, finish = geocode(a), geocode(b)
            route = osrm.fetch_route((start.lat, start.lon), (finish.lat, finish.lon))
            samples = sample_polyline(route.coordinates)
            total = samples[-1][2]
            candidates = stations_along(samples, station_grid(), settings.CORRIDOR_MILES)
            stops = [Stop(c.mile, c.station.price, c, c.off_route_miles) for c in candidates]

            opt = plan_fuel(stops, total, max_range, mpg, 0.0, settings.PRICE_TOLERANCE_PER_GALLON)

            # Same stations, all at one price: the greedy then fills up at the farthest reachable one.
            blind_stops = [Stop(s.mile, 1.0, s, s.detour) for s in stops]
            blind = plan_fuel(blind_stops, total, max_range, mpg, 0.0)
            blind_cost = sum(p.gallons * p.stop.ref.price for p in blind.purchases)

            saved = blind_cost - opt.cost
            pct = 100 * saved / blind_cost if blind_cost else 0.0
            self.stdout.write(
                f"{a + ' -> ' + b:<38}{total:>7.0f}{len(opt.purchases):>10}{opt.cost:>10.2f}"
                f"{len(blind.purchases):>12}{blind_cost:>10.2f}{saved:>10.2f}{pct:>8.1f}%")
