#!/bin/sh
# Prepare the database, load stations (no network), then serve.
set -e
python manage.py migrate --noinput
python manage.py load_stations
# One process, so every request shares the same in-memory route cache.
exec gunicorn config.wsgi --bind 0.0.0.0:8000 --workers 1 --threads 4 --access-logfile -
