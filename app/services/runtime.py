"""One hosted job runner per process. Sleep between due jobs instead of keeping Neon awake."""
from contextlib import contextmanager
import logging
from threading import Event, Thread
import time

from sqlalchemy import select, func
from app.db import SessionLocal, begin_write
from app.models import Job
from app.services.jobs import run_once

wake = Event()
log = logging.getLogger(__name__)


def daily():
    from app.services.discovery import schedule_due
    with SessionLocal.begin() as s:
        begin_write(s)
        schedule_due(s)


def _next_wait():
    with SessionLocal() as s:
        lease = s.scalar(select(func.min(Job.lease_until)).where(Job.state=='running'))
        due = s.scalar(select(func.min(Job.next_run_at)).where(Job.state.in_(['queued','retry_wait'])))
    pending = lease if lease is not None else due
    return 3600 if pending is None else max(1, min(3600,pending-time.time()+.1))


def _consume(stop):
    check_at = 0
    while not stop.is_set():
        wake.clear()
        try:
            if time.monotonic() >= check_at:
                daily()
                check_at=time.monotonic()+3600
            if run_once():
                continue
            delay = min(_next_wait(), max(1,check_at-time.monotonic()))
        except Exception as exc:
            log.warning('Job runner will retry (%s)',type(exc).__name__)
            delay=30
        wake.wait(delay)


@contextmanager
def hosted_runner():
    stop=Event()
    thread=Thread(target=_consume, args=(stop,),name='meos-jobs',daemon=True)
    thread.start()
    try:
        yield
    finally:
        stop.set()
        wake.set()
        thread.join(timeout=3)
