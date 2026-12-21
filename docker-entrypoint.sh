#!/bin/sh
# Prepare the database, load stations (no network), then serve.
set -e
python manage.py migrate --noinput
python manage.py load_stations
exec gunicorn config.wsgi --bind 0.0.0.0:8000 --workers 2 --threads 4 --access-logfile -
