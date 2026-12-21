"""Load `data/stations.csv` into the database. No network.

Runs in one transaction: either every station is loaded, or nothing changes. Running it
again gives the same result.
"""

import csv
from decimal import Decimal
from pathlib import Path
from typing import Any

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import transaction

from stations.models import FuelStation

DEFAULT_PATH = Path(settings.BASE_DIR) / "data" / "stations.csv"
UPDATE_FIELDS = [
    "name",
    "address",
    "city",
    "state",
    "rack_id",
    "price_per_gallon_usd",
    "price_observations",
    "lat",
    "lon",
    "location_precision",
]


class Command(BaseCommand):
    help = "Load data/stations.csv into the database (no network)."

    def add_arguments(self, parser: Any) -> None:
        parser.add_argument("--path", type=Path, default=DEFAULT_PATH)

    def handle(self, *args: Any, **options: Any) -> None:
        stations = read_stations(options["path"])
        with transaction.atomic():
            FuelStation.objects.bulk_create(
                stations,
                update_conflicts=True,
                unique_fields=["opis_id"],
                update_fields=UPDATE_FIELDS,
                batch_size=1000,
            )
            removed, _ = FuelStation.objects.exclude(
                opis_id__in=[station.opis_id for station in stations]
            ).delete()
        self.stdout.write(
            self.style.SUCCESS(f"Loaded {len(stations)} stations ({removed} old ones removed).")
        )


def read_stations(path: Path) -> list[FuelStation]:
    with path.open(encoding="utf-8") as file:
        return [
            FuelStation(
                opis_id=int(row["opis_id"]),
                name=row["name"],
                address=row["address"],
                city=row["city"],
                state=row["state"],
                rack_id=int(row["rack_id"]),
                price_per_gallon_usd=Decimal(row["price_per_gallon_usd"]),
                price_observations=int(row["price_observations"]),
                lat=float(row["lat"]),
                lon=float(row["lon"]),
                location_precision=row["location_precision"],
            )
            for row in csv.DictReader(file)
        ]
