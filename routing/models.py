from django.db import models


class Place(models.Model):
    """A US city/town from the Census Gazetteer, used to geocode without external calls."""

    class Source(models.TextChoices):
        PLACE = 'place', 'Census place'
        COUSUB = 'cousub', 'Census county subdivision'

    state = models.CharField(max_length=2)
    key = models.CharField(max_length=120, help_text='Normalized lookup key')
    name = models.CharField(max_length=120)
    lat = models.FloatField()
    lon = models.FloatField()
    source = models.CharField(max_length=6, choices=Source.choices)
    land_area = models.BigIntegerField(help_text='ALAND, m²; breaks ties between same-name places')

    class Meta:
        indexes = [models.Index(fields=['state', 'key'])]

    def __str__(self):
        return f'{self.name}, {self.state}'


class FuelStation(models.Model):
    """A truck stop from the fuel-price CSV, located at its city's Census point."""

    class Match(models.TextChoices):
        EXACT = 'exact', 'Exact name match'
        FUZZY = 'fuzzy', 'Fuzzy name match'

    opis_id = models.PositiveIntegerField(unique=True)
    name = models.CharField(max_length=120)
    address = models.CharField(max_length=200)
    city = models.CharField(max_length=80)
    state = models.CharField(max_length=2)
    price = models.DecimalField(max_digits=7, decimal_places=4, help_text='USD/gal, mean of the CSV rows')
    price_rows = models.PositiveSmallIntegerField(default=1)
    lat = models.FloatField()
    lon = models.FloatField()
    match = models.CharField(max_length=5, choices=Match.choices)

    def __str__(self):
        return f'{self.name} ({self.city}, {self.state}) ${self.price}'
