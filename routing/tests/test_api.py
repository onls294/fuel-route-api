from unittest import mock

from django.core.cache import cache
from django.test import TestCase, override_settings

from routing.models import FuelStation, Place
from routing.services import planner
from routing.services.osrm import NoRouteFound, Route, RoutingError

# A straight east-west road along latitude 40: about 53 mi per degree of longitude.
LINE = [[lon / 4, 40.0] for lon in range(-400, -319)]  # -100.0 .. -80.0, every 0.25°
ROUTE = Route(duration_hours=16.0, coordinates=LINE)


def station(opis_id, lon, price, lat=40.0):
    return FuelStation(opis_id=opis_id, name=f'Stop {opis_id}', address='I-00', city=f'Town{opis_id}',
                       state='KS', price=price, lat=lat, lon=lon, match='exact')


@override_settings(PRICE_TOLERANCE_PER_GALLON=0.05)
class RouteApiTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        Place.objects.create(state='KS', key='alpha', name='Alpha', lat=40.0, lon=-100.0, source='place', land_area=1)
        Place.objects.create(state='OH', key='omega', name='Omega', lat=40.0, lon=-80.0, source='place', land_area=1)
        FuelStation.objects.bulk_create([
            station(1, -99.9, '3.50'),   # near the start: prices the starting tank
            station(2, -93.0, '3.00'),   # ~370 mi
            station(3, -91.0, '2.50'),   # ~477 mi, cheapest
            station(4, -86.0, '3.20'),   # ~743 mi
            station(5, -84.0, '3.40'),   # ~849 mi
            station(6, -90.0, '1.00', lat=43.0),  # 200 mi off the road: must be ignored
        ])

    def setUp(self):
        cache.clear()
        planner.reset_station_grid()

    def get(self, **params):
        return self.client.get('/api/v1/route/', params)

    @mock.patch('routing.services.osrm.fetch_route', return_value=ROUTE)
    def test_returns_stops_totals_map_and_one_routing_call(self, fetch):
        r = self.get(start='Alpha, KS', finish='Omega, OH')
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertEqual(fetch.call_count, 1)
        self.assertEqual(body['meta']['routing_api_calls'], 1)
        # fill up at the cheapest (3); the destination is still >500 mi away, so top up at 4
        self.assertEqual([s['opis_id'] for s in body['fuel_stops']], [3, 4])
        stops = body['fuel_stops']
        self.assertAlmostEqual(body['totals']['total_fuel_cost_usd'], sum(s['cost_usd'] for s in stops), delta=0.011)
        self.assertEqual(stops[0]['price_per_gallon'], 2.5)
        self.assertAlmostEqual(stops[0]['gallons'], 50 - (500 - stops[0]['mile_marker']) / 10, delta=0.05)
        kinds = [f['properties']['kind'] for f in body['geojson']['features']]
        self.assertEqual(kinds, ['route', 'start', 'finish', 'fuel_stop', 'fuel_stop'])
        self.assertIn('/map/?', body['map_url'])

    @mock.patch('routing.services.osrm.fetch_route', return_value=ROUTE)
    def test_second_request_is_served_from_cache(self, fetch):
        self.get(start='Alpha, KS', finish='Omega, OH')
        body = self.get(start='Alpha, KS', finish='Omega, OH').json()
        self.assertEqual(fetch.call_count, 1)
        self.assertEqual((body['meta']['cache_hit'], body['meta']['routing_api_calls']), (True, 0))

    def test_missing_parameter_is_400(self):
        r = self.get(start='Alpha, KS')
        self.assertEqual((r.status_code, r.json()['error']['code']), (400, 'invalid_request'))

    def test_non_us_inputs_are_400(self):
        self.assertEqual(self.get(start='Toronto, ON', finish='Omega, OH').status_code, 400)
        self.assertEqual(self.get(start='43.65,-79.38', finish='Omega, OH').status_code, 400)
        self.assertEqual(self.get(start='somewhere', finish='Omega, OH').status_code, 400)

    def test_unknown_city_is_404(self):
        r = self.get(start='Atlantis, KS', finish='Omega, OH')
        self.assertEqual((r.status_code, r.json()['error']['code']), (404, 'location_not_found'))

    @mock.patch('routing.services.osrm.fetch_route', side_effect=NoRouteFound('no road'))
    def test_no_route_is_422(self, _):
        self.assertEqual(self.get(start='Alpha, KS', finish='Omega, OH').status_code, 422)

    @mock.patch('routing.services.osrm.fetch_route', return_value=ROUTE)
    def test_gap_longer_than_range_is_422(self, _):
        FuelStation.objects.filter(opis_id__in=[2, 3]).delete()
        planner.reset_station_grid()
        r = self.get(start='Alpha, KS', finish='Omega, OH')
        self.assertEqual((r.status_code, r.json()['error']['code']), (422, 'unreachable'))

    @mock.patch('routing.services.osrm.fetch_route', side_effect=RoutingError('down'))
    def test_routing_failure_is_502(self, _):
        self.assertEqual(self.get(start='Alpha, KS', finish='Omega, OH').status_code, 502)

    @mock.patch('routing.services.osrm.fetch_route', side_effect=RoutingError('slow', timeout=True))
    def test_routing_timeout_is_504(self, _):
        self.assertEqual(self.get(start='Alpha, KS', finish='Omega, OH').status_code, 504)

    def test_map_page_renders(self):
        r = self.client.get('/map/', {'start': 'Alpha, KS', 'finish': 'Omega, OH'})
        self.assertContains(r, 'leaflet.js')

    def test_root_redirects_to_an_example_map(self):
        r = self.client.get('/')
        self.assertEqual(r.status_code, 302)
        self.assertTrue(r['Location'].startswith('/map/?start='))
