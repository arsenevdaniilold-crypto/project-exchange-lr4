from django.conf import settings
from django.contrib.auth.hashers import make_password
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from modules.access.models import Department, DepartmentLevel, Role
from modules.access.repository import assign_role
from modules.accounts.models import AccountStatus, UserAccount, UserSession
from modules.accounts.repository import create_account, issue_session
from modules.audit.models import AuditLog
from modules.moderation.test_storage import create_grade_fixture
from modules.notifications.models import Notification, NotificationType
from modules.projects.models import Project


class AccountStatusTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner, _, cls.project = create_grade_fixture()
        cls.owner.email = "owner@example.test"
        cls.owner.password_hash = make_password("OwnerPass123")
        cls.owner.save(update_fields=["email", "password_hash"])
        root = Department.objects.get(level=DepartmentLevel.UNIVERSITY)
        cls.faculty = Department.objects.create(name="Мой факультет", level=DepartmentLevel.FACULTY, parent=root)
        cls.student = create_account(status=AccountStatus.ACTIVE, pd_consent_at=timezone.now(), full_name="Студент",
                                     department_id=cls.faculty.pk, email="student@example.test", password="LocalPass123")
        cls.admin = UserAccount.objects.create(status="active", pd_consent_at=timezone.now(),
                                               department_id=cls.faculty.pk)
        cls.local_admin = UserAccount.objects.create(status="active", pd_consent_at=timezone.now(),
                                                     department_id=cls.faculty.pk)
        assign_role(user=cls.admin, role=Role.ADMIN)
        assign_role(user=cls.local_admin, role=Role.ADMIN, department=cls.faculty)

    def sign_in(self, user):
        client = Client()
        _, token = issue_session(user=user, ip="127.0.0.1")
        client.cookies[settings.SESSION_COOKIE_NAME] = token
        return client

    def test_block_ends_sessions_sends_notice_and_unlock_allows_new_sign_in(self):
        address = reverse("account_status", args=[self.student.pk])
        sign_in = reverse("sign_in")
        admin = self.sign_in(self.local_admin)
        old_session = self.sign_in(self.student)
        login = {"email": self.student.email, "password": "LocalPass123"}
        self.assertEqual(admin.post(address, {"status": "blocked"}).status_code, 400)
        self.assertEqual(old_session.get(reverse("cabinet")).status_code, 200)
        self.assertRedirects(admin.post(address, {"status": "blocked", "reason": "security"}), address)
        self.assertRedirects(old_session.get(reverse("cabinet")), sign_in)
        self.assertFalse(UserSession.objects.filter(user=self.student, ended_at__isnull=True).exists())
        self.assertContains(self.client.post(sign_in, login), "Учётная запись заблокирована")
        event = Notification.objects.get(type=NotificationType.BLOCK, recipient=self.student)
        self.assertEqual(event.emailoutbox_set.get().to_address, self.student.email)
        audit = AuditLog.objects.get(entity_type="account", entity_id=self.student.pk, reason="security")
        self.assertEqual((audit.old_value["status"], audit.new_value["status"]), ("active", "blocked"))
        self.assertRedirects(admin.post(address, {"status": "active", "reason": "administrative_decision"}), address)
        self.assertRedirects(self.client.post(sign_in, login), reverse("cabinet"))

    def test_close_preserves_project_and_admin_scope(self):
        status = {"status": "closed", "reason": "departure"}
        address = reverse("account_status", args=[self.owner.pk])
        self.assertEqual(self.sign_in(self.local_admin).post(address, status).status_code, 403)
        own = reverse("account_status", args=[self.admin.pk])
        admin = self.sign_in(self.admin)
        self.assertContains(admin.post(own, status), "Последний действующий администратор", status_code=400)
        self.assertEqual(self.sign_in(self.local_admin).post(own, status).status_code, 403)
        self.assertEqual(self.sign_in(self.local_admin).get(own).status_code, 403)
        self.assertRedirects(admin.post(address, status), address)
        self.owner.refresh_from_db()
        self.assertEqual(self.owner.status, AccountStatus.CLOSED)
        self.assertTrue(Project.objects.filter(pk=self.project.pk, author=self.owner).exists())
        self.assertContains(self.client.post(reverse("sign_in"), {"email": self.owner.email, "password": "OwnerPass123"}),
                            "Учётная запись закрыта")
