import csv
from decimal import Decimal
from pathlib import Path

import pytest
from django.conf import settings
from django.core.management import call_command

from stations.models import FuelStation

DATA_DIR = Path(settings.BASE_DIR) / "data"
CSV_HEADER = (
    "opis_id,name,address,city,state,rack_id,price_per_gallon_usd,price_observations,lat,lon,"
    "location_precision\n"
)


def write_csv(path: Path, rows: list[str]) -> Path:
    path.write_text(CSV_HEADER + "\n".join(rows) + "\n")
    return path


@pytest.mark.django_db
def test_loads_every_station_from_the_committed_file() -> None:
    call_command("load_stations")

    assert FuelStation.objects.count() == 6626


@pytest.mark.django_db
def test_running_twice_gives_the_same_result(tmp_path: Path) -> None:
    path = write_csv(tmp_path / "s.csv", ["7,A,I-44,Big Cabin,OK,307,3.00733,1,36.5,-95.2,city"])

    call_command("load_stations", path=path)
    call_command("load_stations", path=path)

    assert FuelStation.objects.count() == 1


@pytest.mark.django_db
def test_updates_changed_prices_and_removes_stations_no_longer_listed(tmp_path: Path) -> None:
    call_command(
        "load_stations",
        path=write_csv(
            tmp_path / "old.csv",
            [
                "7,A,I-44,Big Cabin,OK,307,3.00000,1,36.5,-95.2,city",
                "9,B,I-94,Tomah,WI,420,3.20000,1,43.9,-90.5,city",
            ],
        ),
    )

    call_command(
        "load_stations",
        path=write_csv(
            tmp_path / "new.csv", ["7,A,I-44,Big Cabin,OK,307,3.10000,1,36.5,-95.2,city"]
        ),
    )

    assert list(FuelStation.objects.values_list("opis_id", "price_per_gallon_usd")) == [
        (7, Decimal("3.10000"))
    ]


@pytest.mark.django_db
def test_a_bad_row_leaves_the_database_unchanged(tmp_path: Path) -> None:
    good = "7,A,I-44,Big Cabin,OK,307,3.00000,1,36.5,-95.2,city"
    call_command("load_stations", path=write_csv(tmp_path / "good.csv", [good]))

    # A negative price breaks a database constraint, so the whole load must roll back.
    bad = write_csv(tmp_path / "bad.csv", [good, "9,B,I-94,Tomah,WI,420,-1,1,43.9,-90.5,city"])
    with pytest.raises(Exception, match="price_positive"):
        call_command("load_stations", path=bad)

    assert FuelStation.objects.count() == 1


def test_committed_data_follows_the_cleaning_rules() -> None:
    with (DATA_DIR / "stations.csv").open() as file:
        rows = list(csv.DictReader(file))
    with (DATA_DIR / "fuel-prices.csv").open() as file:
        raw = [row for row in csv.DictReader(file) if row["OPIS Truckstop ID"] == "65092"]

    assert len(rows) == len({row["opis_id"] for row in rows}) == 6626
    assert not {row["state"] for row in rows} & {"ON", "AB", "BC", "MB", "SK", "QC", "NB", "NS"}
    assert all(row["city"] == row["city"].strip() for row in rows)
    # Station 65092 is listed several times with different prices; we keep the mean.
    expected_mean = sum(float(row["Retail Price"]) for row in raw) / len(raw)
    station = next(row for row in rows if row["opis_id"] == "65092")
    assert float(station["price_per_gallon_usd"]) == pytest.approx(expected_mean, abs=1e-5)
    assert int(station["price_observations"]) == len(raw)
