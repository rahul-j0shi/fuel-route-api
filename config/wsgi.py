"""WSGI entry point, used by gunicorn and by runserver."""

import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

application = get_wsgi_application()

from routing.warmup import warm_up  # noqa: E402  # needs the app registry from the line above

warm_up()
