"""Load Census places and the fuel-price CSV into the database.

    python manage.py load_data

Everything is read from ./data, so it runs offline in a few seconds and can be re-run
safely (each run replaces the previous data inside one transaction).
"""

import csv
import io
import zipfile
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import transaction

from routing.models import FuelStation, Place
from routing.services.normalize import US_STATES, display_name, name_keys
from routing.services.places import PlaceIndex, PlaceRecord

DATA_DIR = Path(settings.BASE_DIR) / 'data'
GAZETTEER_FILES = {
    'place': '2024_Gaz_place_national.zip',
    'cousub': '2024_Gaz_cousubs_national.zip',
}
FUEL_CSV = 'fuel-prices-for-be-assessment.csv'


def read_gazetteer(path: Path, source: str):
    with zipfile.ZipFile(path) as zf:
        raw = zf.read(zf.namelist()[0]).decode('latin-1')
    reader = csv.reader(io.StringIO(raw), delimiter='\t')
    header = [h.strip() for h in next(reader)]
    for row in reader:
        rec = dict(zip(header, (c.strip() for c in row)))
        if rec['USPS'] not in US_STATES:
            continue  # Puerto Rico and territories: the assessment is about the USA proper
        keys = name_keys(rec['NAME'])
        aliases = {k[:-5] for k in keys if k.endswith(' city')} - keys
        for key in keys | aliases:
            yield PlaceRecord(
                state=rec['USPS'],
                key=key,
                name=display_name(rec['NAME']),
                lat=float(rec['INTPTLAT']),
                lon=float(rec['INTPTLONG']),
                source=source,
                land_area=int(rec['ALAND']),
                alias=key in aliases,
            )


def read_stations(path: Path):
    """Group CSV rows by OPIS id; the same truck stop appears with several prices."""
    groups = defaultdict(list)
    with open(path, encoding='utf-8', newline='') as fh:
        for row in csv.DictReader(fh):
            groups[int(row['OPIS Truckstop ID'])].append(row)
    return groups


class Command(BaseCommand):
    help = 'Load Census places and fuel stations from ./data (offline, idempotent).'

    def handle(self, *args, **options):
        records = []
        for source, filename in GAZETTEER_FILES.items():
            records.extend(read_gazetteer(DATA_DIR / filename, source))
        index = PlaceIndex(records)

        groups = read_stations(DATA_DIR / FUEL_CSV)
        stats = Counter(csv_rows=sum(len(v) for v in groups.values()), opis_ids=len(groups))
        stations, unmatched = [], Counter()
        for opis_id, rows in groups.items():
            first = rows[0]
            state, city = first['State'].strip(), first['City'].strip()
            if state not in US_STATES:
                stats['skipped_non_us_ids'] += 1
                continue
            place, how = index.lookup(state, city)
            if place is None:
                unmatched[(city, state)] += 1
                stats['unlocated_ids'] += 1
                continue
            stats[f'located_{how}'] += 1
            prices = [Decimal(r['Retail Price']) for r in rows]
            stations.append(FuelStation(
                opis_id=opis_id,
                name=first['Truckstop Name'].strip(),
                address=first['Address'].strip(),
                city=city,
                state=state,
                price=(sum(prices) / len(prices)).quantize(Decimal('0.0001')),
                price_rows=len(prices),
                lat=place.lat,
                lon=place.lon,
                match=how,
            ))

        with transaction.atomic():
            Place.objects.all().delete()
            FuelStation.objects.all().delete()
            Place.objects.bulk_create(
                [Place(state=r.state, key=r.key, name=r.name, lat=r.lat, lon=r.lon,
                       source=r.source, land_area=r.land_area) for r in index.records()],
                batch_size=2000,
            )
            FuelStation.objects.bulk_create(stations, batch_size=2000)

        us_ids = stats['opis_ids'] - stats['skipped_non_us_ids']
        located = stats['located_exact'] + stats['located_fuzzy']
        self.stdout.write(self.style.SUCCESS(
            f"Places: {len(index)} lookup keys.\n"
            f"Fuel CSV: {stats['csv_rows']} rows, {stats['opis_ids']} unique OPIS ids "
            f"({stats['skipped_non_us_ids']} Canadian ids skipped).\n"
            f"US stations located: {located}/{us_ids} ({100 * located / us_ids:.1f}%): "
            f"{stats['located_exact']} exact, {stats['located_fuzzy']} fuzzy; "
            f"{stats['unlocated_ids']} not located."
        ))
        if unmatched and options['verbosity'] > 1:
            for (city, state), n in unmatched.most_common():
                self.stdout.write(f'  not located: {city}, {state} ({n})')
