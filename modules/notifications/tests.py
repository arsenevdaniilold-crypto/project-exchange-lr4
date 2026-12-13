from django.core.exceptions import ValidationError
from django.db import transaction
from django.test import TestCase
from django.utils import timezone

from modules.accounts.models import UserAccount

from .models import EmailOutbox, EmailStatus, Notification, NotificationType
from .service import notify, queue_email


class NotificationTests(TestCase):
    def setUp(self):
        self.recipient = UserAccount.objects.create(
            email="recipient@example.test", pd_consent_at=timezone.now(), status="active",
        )

    def test_create_notification_and_queue_email(self):
        event = notify(recipient_id=self.recipient.pk, kind=NotificationType.MODERATION)
        stored = Notification.objects.get()
        self.assertEqual(stored.recipient_id, self.recipient.pk)
        self.assertEqual(stored.type, NotificationType.MODERATION)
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

    def test_invalid_or_missing_address_creates_no_records(self):
        self.recipient.email = None
        self.recipient.save(update_fields=["email"])
        with self.assertRaises(ValidationError):
            notify(recipient_id=self.recipient.pk, kind=NotificationType.ADMIN_ALERT)
        with self.assertRaises(ValidationError):
            queue_email(to_address="missing-at", template="notification", data={"type": NotificationType.ADMIN_ALERT})
        too_long = "a" * 64 + "@" + ".".join(["b" * 63, "c" * 63, "d" * 63, "test"])
        with self.assertRaises(ValidationError):
            queue_email(to_address=too_long, template="notification", data={"type": NotificationType.ADMIN_ALERT})
        self.assertFalse(Notification.objects.exists())
        self.assertFalse(EmailOutbox.objects.exists())

    def test_direct_queue_email_uses_callers_transaction(self):
        with self.assertRaises(RuntimeError), transaction.atomic():
            item = queue_email(
                to_address=self.recipient.email, template="notification", data={"type": NotificationType.ADMIN_ALERT},
            )
            self.assertEqual(EmailOutbox.objects.get(pk=item.pk).status, EmailStatus.QUEUED)
            raise RuntimeError("Искусственный откат.")
        self.assertFalse(EmailOutbox.objects.exists())
