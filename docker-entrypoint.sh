#!/bin/sh
# Prepare the database, load stations (no network), then serve.
set -e
python manage.py migrate --noinput
python manage.py load_stations
exec gunicorn config.wsgi --config gunicorn.conf.py
