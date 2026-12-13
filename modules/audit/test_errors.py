from datetime import timedelta
from unittest.mock import patch

from django.db import connection
from django.test import TestCase
from django.utils import timezone

from modules.access.models import Role
from modules.access.repository import assign_role
from modules.accounts.models import UserAccount
from modules.notifications.models import EmailOutbox, Notification, NotificationType

from .errors import OperationError, report_error
from .models import ErrorLog


class ErrorReportTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = UserAccount.objects.create(email="admin@example.test", pd_consent_at=timezone.now(), status="active")
        assign_role(user=cls.admin, role=Role.ADMIN)

    def test_five_errors_create_five_records_and_one_alert(self):
        for _ in range(5):
            report_error(OperationError.STORAGE_UNAVAILABLE, actor_id=self.admin.pk)
        self.assertEqual(ErrorLog.objects.filter(source="storage", user_id=self.admin.pk).count(), 5)
        self.assertEqual(ErrorLog.objects.filter(alerted=True).count(), 1)
        self.assertEqual(Notification.objects.filter(type=NotificationType.ADMIN_ALERT, recipient=self.admin).count(), 1)
        self.assertEqual(EmailOutbox.objects.count(), 1)
        self.assertFalse(any(self.admin.email in row.description for row in ErrorLog.objects.all()))

    def test_different_sources_and_ten_minute_boundary(self):
        first = timezone.now()
        with patch("modules.audit.errors.timezone.now", return_value=first):
            report_error(OperationError.STORAGE_UNAVAILABLE)
            report_error(OperationError.PROJECT_SAVE_FAILED)
            report_error(OperationError.STORAGE_CLEANUP_FAILED)
        self.assertEqual(Notification.objects.count(), 2)
        with patch("modules.audit.errors.timezone.now", return_value=first + timedelta(minutes=10)):
            report_error(OperationError.STORAGE_UNAVAILABLE)
        self.assertEqual(Notification.objects.count(), 3)

    def test_notification_db_error_does_not_discard_record(self):
        with patch("modules.notifications.service.queue_email", side_effect=self.fail_on_database):
            report_error(OperationError.STORAGE_UNAVAILABLE)
        self.assertFalse(Notification.objects.exists())
        self.assertEqual(ErrorLog.objects.count(), 1)
        self.assertFalse(ErrorLog.objects.get().alerted)

    def test_recipient_lookup_db_error_does_not_discard_record(self):
        with patch("modules.audit.errors.users.get_users_with_role", side_effect=self.fail_on_database):
            report_error(OperationError.STORAGE_UNAVAILABLE)
        self.assertEqual(ErrorLog.objects.count(), 1)
        self.assertFalse(ErrorLog.objects.get().alerted)

    @staticmethod
    def fail_on_database(*args, **kwargs):
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1 / 0")
