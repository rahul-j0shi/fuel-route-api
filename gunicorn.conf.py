"""Gunicorn settings. Python runs one CPU-bound request at a time per process, so we
scale with processes (one per core) and use a few threads each for time spent waiting
on OSRM."""

import multiprocessing
import os

bind = "0.0.0.0:8000"
workers = int(os.environ.get("WEB_CONCURRENCY", multiprocessing.cpu_count()))
threads = int(os.environ.get("GUNICORN_THREADS", 4))
accesslog = "-"
