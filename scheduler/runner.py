"""Периодические задачи с координацией между копиями приложения."""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone as utc_zone

from django.db import DatabaseError, connection
from django.utils import timezone

from modules.audit.errors import OperationError, report_error
from modules.audit.jobs import begin_run, finish_run


logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Job:
    name: str
    interval_minutes: int
    handler: Callable[[], None]

    def __post_init__(self):
        if not self.name or len(self.name) > 80 or self.interval_minutes < 1:
            raise ValueError("У фоновой задачи должны быть имя и положительный интервал.")

    def slot(self, at):
        interval = self.interval_minutes * 60
        seconds = int(at.timestamp())
        return datetime.fromtimestamp(seconds - seconds % interval, tz=utc_zone.utc)


def _report_failure():
    try:
        report_error(OperationError.SCHEDULED_JOB_FAILED)
    except DatabaseError:
        logger.error("Не удалось записать сбой фоновой задачи.")


def run_slot(job, at):
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_try_advisory_lock(hashtextextended(%s, 5738))", (job.name,))
        acquired = cursor.fetchone()[0]
    if not acquired:
        return False
    try:
        run_id = begin_run(job.name, job.slot(at))
        if run_id is None:
            return False
        try:
            job.handler()
        except Exception:
            finish_run(run_id, succeeded=False)
            _report_failure()
        else:
            finish_run(run_id, succeeded=True)
        return True
    finally:
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_unlock(hashtextextended(%s, 5738))", (job.name,))


def tick(jobs, *, at=None):
    current_time = at or timezone.now()
    launched = 0
    for job in jobs:
        try:
            launched += run_slot(job, current_time)
        except DatabaseError:
            _report_failure()
    return launched
