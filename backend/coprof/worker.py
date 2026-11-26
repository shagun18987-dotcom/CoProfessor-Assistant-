"""Standalone worker process:  python -m coprof.worker   (scale with N replicas)."""
import signal
import threading

from coprof.db import init_db
from coprof.jobs import worker_loop
from coprof.observability import setup_logging

if __name__ == "__main__":
    setup_logging(json_logs=True)
    init_db()
    stop = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.set())
    worker_loop(stop)
