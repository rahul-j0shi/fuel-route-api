"""The fuel station catalogue: one row per truck stop from the price file."""

from django.db import models


class LocationPrecision(models.TextChoices):
    """How the station's coordinates were found."""

    CITY = "city", "City centre (exact name match)"
    CITY_FUZZY = "city_fuzzy", "City centre (close name match)"
    GEOCODER = "geocoder", "Geocoder lookup"


class FuelStation(models.Model):
    """A truck stop and its diesel price.

    Coordinates are found once, offline, by `build_station_geodata`. They are never
    looked up while serving a request.
    """

    opis_id = models.PositiveIntegerField(unique=True, help_text="OPIS Truckstop ID")
    name = models.CharField(max_length=200)
    address = models.CharField(max_length=300)
    city = models.CharField(max_length=100)
    state = models.CharField(max_length=2, db_index=True)
    rack_id = models.PositiveIntegerField(help_text="OPIS wholesale rack; not used for planning")
    price_per_gallon_usd = models.DecimalField(
        max_digits=8,
        decimal_places=5,
        help_text="Mean of all prices listed for this station",
    )
    price_observations = models.PositiveSmallIntegerField(
        help_text="How many rows in the price file listed this station",
    )
    lat = models.FloatField()
    lon = models.FloatField()
    location_precision = models.CharField(max_length=16, choices=LocationPrecision.choices)

    class Meta:
        ordering = ["opis_id"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(price_per_gallon_usd__gt=0),
                name="fuel_station_price_positive",
            ),
            models.CheckConstraint(
                condition=models.Q(lat__gte=-90, lat__lte=90, lon__gte=-180, lon__lte=180),
                name="fuel_station_coordinates_valid",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.name} ({self.city}, {self.state})"
