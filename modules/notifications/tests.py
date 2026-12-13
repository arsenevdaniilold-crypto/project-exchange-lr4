from django.db import transaction
from django.test import TestCase
from django.utils import timezone

from modules.accounts.models import UserAccount

from .models import EmailOutbox, EmailStatus, Notification, NotificationType
from .service import notify


class NotificationTests(TestCase):
    def setUp(self):
        self.recipient = UserAccount.objects.create(
            email="recipient@example.test", pd_consent_at=timezone.now(), status="active",
        )

    def test_create_notification_and_queue_email(self):
        event = notify(recipient_id=self.recipient.pk, kind=NotificationType.MODERATION)
        self.assertEqual(Notification.objects.get().recipient_id, self.recipient.pk)
        self.assertFalse(event.is_read)
        self.assertIsNotNone(event.created_at)
        queued = EmailOutbox.objects.get(notification_id=event.pk)
        self.assertEqual(queued.status, EmailStatus.QUEUED)
        self.assertEqual(queued.to_address, self.recipient.email)

    def test_outer_transaction_rollback_discards_both_rows(self):
        with self.assertRaises(RuntimeError), transaction.atomic():
            notify(recipient_id=self.recipient.pk, kind=NotificationType.ADMIN_ALERT)
            raise RuntimeError("Искусственный откат.")
        self.assertFalse(Notification.objects.exists())
        self.assertFalse(EmailOutbox.objects.exists())

    def test_unknown_type_is_not_enqueued(self):
        with self.assertRaises(ValueError):
            notify(recipient_id=self.recipient.pk, kind="unknown")
        self.assertFalse(Notification.objects.exists())
        self.assertFalse(EmailOutbox.objects.exists())
