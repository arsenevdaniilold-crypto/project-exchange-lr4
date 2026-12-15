from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Event
from unittest.mock import Mock

from django.db import connections
from django.test import TestCase, TransactionTestCase

from modules.audit.models import ErrorLog, ScheduledRun

from .runner import Job, tick


START = datetime(2026, 12, 15, 10, 0, tzinfo=timezone.utc)


class SchedulerTest(TestCase):
    def test_runs_once_per_minute_and_records_five_slots(self):
        task = Job("each-minute", 1, Mock())
        for minute in range(5):
            slot = START + timedelta(minutes=minute)
            self.assertEqual(tick([task], at=slot), 1)
            self.assertEqual(tick([task], at=slot + timedelta(seconds=30)), 0)
        self.assertEqual(task.handler.call_count, 5)
        self.assertEqual(ScheduledRun.objects.filter(job=task.name, outcome="succeeded").count(), 5)

    def test_one_failure_does_not_stop_next_task_or_next_interval(self):
        first = Job("may-fail", 1, Mock(side_effect=[RuntimeError("test safety"), None]))
        second = Job("works", 1, Mock())
        tick([first, second], at=START)
        tick([first, second], at=START + timedelta(minutes=1))
        self.assertEqual(second.handler.call_count, 2)
        self.assertEqual(
            list(ScheduledRun.objects.filter(job=first.name).order_by("scheduled_at").values_list("outcome", flat=True)),
            ["failed", "succeeded"],
        )
        self.assertTrue(ErrorLog.objects.filter(source="scheduler").exists())

    def test_next_interval_marks_an_interrupted_run_failed(self):
        task = Job("interrupted", 1, Mock())
        orphan = ScheduledRun.objects.create(job=task.name, scheduled_at=START)
        self.assertEqual(tick([task], at=START + timedelta(minutes=1)), 1)
        orphan.refresh_from_db()
        self.assertEqual(orphan.outcome, ScheduledRun.Outcome.FAILED)
        self.assertIsNotNone(orphan.finished_at)


class SchedulerConcurrencyTest(TransactionTestCase):
    def test_two_workers_cannot_share_a_slot_or_overlap_next_slot(self):
        begun = Event()
        release = Event()

        def wait_inside_job():
            begun.set()
            if not release.wait(5):
                raise TimeoutError

        task = Job("concurrent-test", 1, wait_inside_job)
        self.addCleanup(ScheduledRun.objects.filter(job=task.name).delete)

        def worker():
            try:
                return tick([task], at=START)
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=1) as executor:
            running = executor.submit(worker)
            try:
                self.assertTrue(begun.wait(5))
                self.assertEqual(tick([task], at=START), 0)
                self.assertEqual(tick([task], at=START + timedelta(minutes=1)), 0)
            finally:
                release.set()
            self.assertEqual(running.result(timeout=5), 1)
        self.assertEqual(tick([task], at=START), 0)
        self.assertEqual(ScheduledRun.objects.filter(job=task.name, outcome="succeeded").count(), 1)
