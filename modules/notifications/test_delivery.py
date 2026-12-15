from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Event
from unittest.mock import patch

from django.db import connections
from django.test import TestCase, TransactionTestCase
from django.utils import timezone

from integrations.mail.smtp import SendResult
from modules.audit.models import ErrorLog
from scheduler.registry import process_email_queue

from .delivery import deliver_due_letters
from .models import EmailOutbox, EmailStatus


def queued(at=None):
    now = at or timezone.now()
    return EmailOutbox.objects.create(to_address="student@lr4.test", subject="Тест", body="Тест",
                                      created_at=now, next_try_at=now)


class DeliveryTest(TestCase):
    def test_outage_and_recovery_follow_retry_schedule(self):
        created = timezone.now()
        item = queued(created)
        with patch("modules.notifications.delivery.send_mail", return_value=SendResult(False, "SMTP недоступен")) as send:
            now = created
            for attempt, delay in enumerate((1, 5, 15, 60), 1):
                with patch("modules.notifications.delivery.timezone.now", return_value=now):
                    process_email_queue()
                    self.assertEqual(deliver_due_letters(), (0, 0))
                item.refresh_from_db()
                self.assertEqual(item.attempts, attempt)
                self.assertEqual(item.next_try_at, now + timedelta(minutes=delay))
                now = item.next_try_at
            self.assertEqual(send.call_count, 4)
        self.assertTrue(ErrorLog.objects.filter(source="mail").exists())
        with patch("modules.notifications.delivery.send_mail", return_value=SendResult(True)) as send:
            with patch("modules.notifications.delivery.timezone.now", return_value=now):
                self.assertEqual(deliver_due_letters(), (1, 0))
                self.assertEqual(deliver_due_letters(), (0, 0))
            self.assertEqual(send.call_count, 1)
        item.refresh_from_db()
        self.assertEqual(item.status, EmailStatus.SENT)
        self.assertEqual(item.sent_at, now)

    def test_expires_at_48_hours(self):
        expired = queued(timezone.now() - timedelta(hours=48))
        with patch("modules.notifications.delivery.send_mail") as send:
            self.assertEqual(deliver_due_letters(), (0, 1))
            send.assert_not_called()
        expired.refresh_from_db()
        self.assertEqual(expired.status, EmailStatus.FAILED)


class DeliveryConcurrencyTest(TransactionTestCase):
    def test_second_worker_skips_locked_letter(self):
        item = queued()
        self.addCleanup(EmailOutbox.objects.filter(pk=item.pk).delete)
        entered = Event()
        release = Event()

        def fake_delivery(**message):
            entered.set()
            if not release.wait(5):
                raise TimeoutError
            return SendResult(True)

        def worker():
            try:
                return deliver_due_letters()
            finally:
                connections.close_all()

        with patch("modules.notifications.delivery.send_mail", side_effect=fake_delivery) as send:
            with ThreadPoolExecutor(max_workers=1) as executor:
                first = executor.submit(worker)
                try:
                    self.assertTrue(entered.wait(5))
                    self.assertEqual(deliver_due_letters(), (0, 0))
                finally:
                    release.set()
                self.assertEqual(first.result(timeout=5), (1, 0))
            self.assertEqual(send.call_count, 1)
        item.refresh_from_db()
        self.assertEqual(item.status, EmailStatus.SENT)
