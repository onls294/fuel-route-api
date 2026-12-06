import random
from functools import lru_cache

from django.test import SimpleTestCase

from routing.services.optimizer import RangeGapError, Stop, plan_fuel

R, MPG = 500, 10


def plan(stops, total, start_price=3.0):
    return plan_fuel([Stop(m, p) for m, p in stops], total, R, MPG, start_price)


def bought(p):
    return [(round(x.stop.mile, 3), round(x.gallons, 3)) for x in p.purchases]


class GreedyCases(SimpleTestCase):
    def test_short_trip_needs_no_stop(self):
        p = plan([(100, 3.0)], 450)
        self.assertEqual(p.purchases, [])
        self.assertEqual(p.cost, 0)
        self.assertAlmostEqual(p.trip_cost, 45 * 3.0)  # 450 mi of the starting tank

    def test_start_equals_destination(self):
        p = plan([], 0)
        self.assertEqual((p.cost, p.trip_cost, p.purchases), (0, 0, []))

    def test_buys_only_the_shortfall_to_the_destination(self):
        # 700 mi: reach mile 400 with 100 mi left, need 300 more -> 20 gal.
        p = plan([(400, 3.0)], 700)
        self.assertEqual(bought(p), [(400, 20.0)])
        self.assertAlmostEqual(p.cost, 60.0)

    def test_skips_expensive_station_when_cheaper_is_ahead(self):
        # 900 mi. At 450 ($4) a cheaper one (600, $3) is in range: buy just enough to get there.
        p = plan([(450, 4.0), (600, 3.0)], 900)
        # tank reaches 450 with 50 mi; 600 is 150 away -> buy 10 gal; then 300 more at $3 -> 30 gal
        self.assertEqual(bought(p), [(450, 10.0), (600, 30.0)])
        self.assertAlmostEqual(p.cost, 10 * 4 + 30 * 3)

    def test_skips_a_station_entirely_when_fuel_suffices(self):
        # Cheaper station ahead is reachable on the current tank: the $4 one gets 0 gal, no stop.
        p = plan([(100, 4.0), (450, 3.0)], 900)
        self.assertEqual(bought(p), [(450, 40.0)])  # arrive with 50 mi, need 450 more

    def test_fills_up_when_everything_ahead_is_pricier(self):
        # 1200 mi: from 480 ($2) the next stations are dearer -> fill (48 gal) and go to the cheapest.
        p = plan([(480, 2.0), (700, 5.0), (900, 4.0)], 1200)
        self.assertEqual(bought(p)[0], (480, 48.0))
        self.assertEqual(bought(p)[1][0], 900)

    def test_station_exactly_at_range_is_reachable(self):
        p = plan([(500, 3.0)], 800)
        self.assertEqual(bought(p), [(500, 30.0)])

    def test_gap_larger_than_range_raises(self):
        with self.assertRaises(RangeGapError) as ctx:
            plan([(300, 3.0), (900, 3.0)], 1200)
        self.assertEqual(ctx.exception.at_mile, 300)

    def test_no_station_before_destination_raises(self):
        with self.assertRaises(RangeGapError):
            plan([], 700)

    def test_trip_cost_counts_burned_fuel_fifo(self):
        # 700 mi, start tank at $3, 20 gal bought at $4: burned = 50 gal@3 + 20 gal@4.
        p = plan([(400, 4.0)], 700, start_price=3.0)
        self.assertAlmostEqual(p.trip_cost, 50 * 3 + 20 * 4)


def optimal_cost(stops, total, rng):
    """Exact minimum by DP over integer fuel levels (miles); valid for integer inputs."""
    pts = sorted(stops)

    @lru_cache(maxsize=None)
    def best(i, fuel):
        pos = pts[i][0] if i >= 0 else 0
        price = pts[i][1] if i >= 0 else None
        res = float('inf')
        for f in range(fuel, rng + 1) if price is not None else [fuel]:
            extra = (f - fuel) / MPG * (price or 0)
            if total - pos <= f:
                res = min(res, extra)
            for j in range(i + 1, len(pts)):
                d = pts[j][0] - pos
                if d > f:
                    break
                res = min(res, extra + best(j, f - d))
        return res

    return best(-1, rng)


class GreedyIsOptimal(SimpleTestCase):
    def test_matches_brute_force_on_random_small_routes(self):
        rnd = random.Random(7)
        rng = 12
        checked = 0
        for _ in range(300):
            total = rnd.randint(13, 40)
            stops = {}
            for _ in range(rnd.randint(2, 7)):
                stops[rnd.randint(1, total - 1)] = rnd.choice([2.0, 3.0, 3.5, 4.0, 5.0])
            stops = list(stops.items())
            expected = optimal_cost(stops, total, rng)
            try:
                got = plan_fuel([Stop(m, p) for m, p in stops], total, rng, MPG, 0).cost
            except RangeGapError:
                self.assertEqual(expected, float('inf'))
                continue
            self.assertAlmostEqual(got, expected, places=9, msg=f'{stops=} {total=}')
            checked += 1
        self.assertGreater(checked, 100)


class DetoursAndTolerance(SimpleTestCase):
    def test_detour_is_paid_on_the_way_in_and_out(self):
        # Station at mile 400, 10 mi off route: 410 mi to reach it, 10 back + 300 to finish.
        p = plan_fuel([Stop(400, 3.0, None, 10)], 700, R, MPG, 3.0)
        # arrive with 90 mi, need 310 -> buy 220 mi = 22 gal
        self.assertAlmostEqual(p.gallons_purchased, 22.0)
        self.assertAlmostEqual(p.miles_driven, 720.0)

    def test_station_out_of_reach_because_of_detour(self):
        # 495 on the route but 10 mi off: 505 > 500, unreachable.
        with self.assertRaises(RangeGapError):
            plan_fuel([Stop(495, 3.0, None, 10)], 800, R, MPG, 3.0)

    def test_tolerance_skips_penny_savings(self):
        stops = [Stop(450, 3.00), Stop(470, 2.98), Stop(900, 3.00)]
        exact = plan_fuel(stops, 1300, R, MPG, 3.0, tolerance=0)
        loose = plan_fuel(stops, 1300, R, MPG, 3.0, tolerance=0.05)
        self.assertLess(len(loose.purchases), len(exact.purchases) + 1)
        self.assertNotIn(450, [x.stop.mile for x in loose.purchases])  # 2 cents isn't worth a stop

    def test_tolerance_cost_bound_on_random_routes(self):
        rnd = random.Random(11)
        for _ in range(300):
            total = rnd.randint(600, 3000)
            stops = [Stop(rnd.uniform(1, total - 1), rnd.uniform(2.7, 4.0)) for _ in range(rnd.randint(5, 60))]
            try:
                exact = plan_fuel(stops, total, R, MPG, 3.0, 0)
            except RangeGapError:
                continue
            loose = plan_fuel(stops, total, R, MPG, 3.0, 0.05)
            self.assertLessEqual(loose.cost, exact.cost + 0.05 * loose.gallons_purchased + 1e-6)
