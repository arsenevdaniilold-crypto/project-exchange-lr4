from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from modules.access.models import Department, DepartmentLevel, Role
from modules.access.repository import assign_role
from modules.accounts.models import AccountStatus, LoginLog, UserAccount
from modules.accounts.repository import create_account
from modules.notifications.models import Notification, NotificationType


class LoginAlertTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        root = Department.objects.get(level=DepartmentLevel.UNIVERSITY)
        faculty = Department.objects.create(name="Свой факультет", level=DepartmentLevel.FACULTY, parent=root)
        outside = Department.objects.create(name="Чужой факультет", level=DepartmentLevel.FACULTY, parent=root)
        cls.account = create_account(email="student@example.test", password="LocalPass123", full_name="Студент",
                                     pd_consent_at=timezone.now(), status=AccountStatus.ACTIVE, department_id=faculty.pk)
        cls.other = UserAccount.objects.create(email="other@example.test", status=AccountStatus.ACTIVE,
                                               pd_consent_at=timezone.now())
        cls.recipients = []
        for label, scope in (("general", None), ("faculty", faculty), ("outside", outside)):
            admin = UserAccount.objects.create(email=f"{label}@example.test", status=AccountStatus.ACTIVE,
                                                pd_consent_at=timezone.now())
            assign_role(user=admin, role=Role.ADMIN, department=scope)
            if scope == faculty or scope is None:
                cls.recipients.append(admin.pk)

    def seed_attempts(self, user, count, at):
        LoginLog.objects.bulk_create(
            LoginLog(user=user, ip="127.0.0.1", success=False, attempted_at=at) for _ in range(count)
        )

    def test_sixteenth_attempt_alerts_only_admins_in_scope_once(self):
        route = reverse("sign_in")
        now = timezone.now()
        self.seed_attempts(self.account, 14, now)
        self.seed_attempts(self.account, 10, now - timedelta(seconds=61))
        self.seed_attempts(self.other, 14, now)
        correct = {"email": self.account.email, "password": "LocalPass123"}
        self.assertRedirects(self.client.post(route, correct), reverse("cabinet"))
        notices = Notification.objects.filter(type=NotificationType.ADMIN_ALERT)
        self.assertFalse(notices.exists())
        self.assertEqual(self.client.post(route, {"email": self.account.email, "password": ""}).status_code, 200)
        self.assertCountEqual(notices.values_list("recipient_id", flat=True), self.recipients)
        self.assertEqual(notices.filter(emailoutbox__isnull=False).count(), 2)
        self.assertNotIn(self.account.email, notices.first().message)
        self.assertEqual(self.client.post(route, {"email": self.account.email, "password": "wrong"}).status_code, 200)
        self.assertEqual(notices.count(), 2)
        self.account.refresh_from_db()
        self.assertIsNotNone(self.account.last_login_alert_at)

    def test_new_alert_after_window_elapsed(self):
        now = timezone.now()
        UserAccount.objects.filter(pk=self.account.pk).update(last_login_alert_at=now - timedelta(seconds=61))
        self.seed_attempts(self.account, 15, now)
        self.client.post(reverse("sign_in"), {"email": self.account.email, "password": "wrong"})
        self.assertEqual(Notification.objects.filter(type=NotificationType.ADMIN_ALERT).count(), 2)
