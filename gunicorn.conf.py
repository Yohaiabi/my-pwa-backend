"""Gunicorn configuration. Loaded automatically by `gunicorn app:app`.

Why this file exists: on Render the service once booted with a master process
that never spawned a worker, so the port was open but every request hung.
Running two workers with explicit timeouts and logging makes that failure
visible in the logs and keeps one bad worker from taking the whole service down.
"""
import os

bind = f"0.0.0.0:{os.environ.get('PORT', '10000')}"
workers = int(os.environ.get("WEB_CONCURRENCY", "2"))
worker_class = "sync"
timeout = 60            # kill and respawn a worker stuck longer than this
graceful_timeout = 30
keepalive = 5
max_requests = 500      # recycle workers periodically to avoid slow leaks
max_requests_jitter = 50

accesslog = "-"         # request log to stdout (shows up in Render logs)
errorlog = "-"
loglevel = "info"
