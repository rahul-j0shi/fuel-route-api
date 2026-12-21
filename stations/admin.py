from django.contrib import admin

from stations.models import FuelStation


@admin.register(FuelStation)
class FuelStationAdmin(admin.ModelAdmin):
    list_display = [
        "opis_id",
        "name",
        "city",
        "state",
        "price_per_gallon_usd",
        "location_precision",
    ]
    list_filter = ["state", "location_precision"]
    search_fields = ["name", "city", "opis_id"]
