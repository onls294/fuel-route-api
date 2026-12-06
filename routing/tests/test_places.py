from django.test import SimpleTestCase

from routing.services.normalize import basic, name_keys
from routing.services.places import PlaceIndex, PlaceRecord


class NormalizeTests(SimpleTestCase):
    def test_saint_and_punctuation(self):
        self.assertEqual(basic('St. Cloud'), basic('Saint Cloud'))
        self.assertEqual(basic('East Saint Louis'), 'east st louis')

    def test_census_suffix_is_stripped_once(self):
        self.assertIn('oklahoma city', name_keys('Oklahoma City city'))
        self.assertIn('indianapolis', name_keys('Indianapolis city (balance)'))
        self.assertIn('augusta', name_keys('Augusta-Richmond County consolidated government (balance)'))


def rec(name, source='place', area=1, alias=False):
    return PlaceRecord('TX', basic(name), name, 30.0, -97.0, source, area, alias)


class PlaceIndexTests(SimpleTestCase):
    def test_place_beats_county_subdivision(self):
        idx = PlaceIndex([rec('Pecos', 'cousub', area=10**9), rec('Pecos', 'place', area=10)])
        self.assertEqual(idx.lookup('TX', 'Pecos')[0].source, 'place')

    def test_larger_area_breaks_ties(self):
        idx = PlaceIndex([rec('Austin', area=5), rec('Austin', area=50)])
        self.assertEqual(idx.lookup('TX', 'austin')[0].land_area, 50)

    def test_alias_never_beats_real_name(self):
        idx = PlaceIndex([rec('Boise', alias=True, area=10**9), rec('Boise', area=1)])
        self.assertFalse(idx.lookup('TX', 'Boise')[0].alias)

    def test_fuzzy_fallback_and_miss(self):
        idx = PlaceIndex([rec('Amarillo')])
        self.assertEqual(idx.lookup('TX', 'Amarilo')[1], 'fuzzy')
        self.assertEqual(idx.lookup('TX', 'Nowhere'), (None, None))
