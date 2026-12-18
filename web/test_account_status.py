from django.conf import settings
from django.contrib.auth.hashers import make_password
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from modules.access.models import Department, DepartmentLevel, Role
from modules.access.repository import assign_role
from modules.accounts.models import AccountStatus, UserAccount, UserSession
from modules.accounts.repository import create_account, issue_session
from modules.accounts.profile import change_name
from modules.accounts.models import ProfileNameRevision, EmailToken
from modules.access.users import get_user
from modules.notifications.models import EmailOutbox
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

    def test_closure_transfers_active_and_archived_projects_atomically(self):
        admin = self.sign_in(self.admin)
        _, _, archived = create_grade_fixture()
        Project.objects.filter(pk=archived.pk).update(archived_at=timezone.now())
        projects = Project.objects.filter(pk__in=[self.project.pk, archived.pk])
        projects.update(moderator_id=self.student.pk)
        address = reverse("account_status", args=[self.student.pk])
        fields = {"status": "closed", "reason": "departure"}
        assign_role(user=self.local_admin, role=Role.MODERATOR, department=self.faculty)
        for invalid in ("", self.owner.pk, self.local_admin.pk):
            self.assertEqual(admin.post(address, {**fields, "replacement_id": invalid}).status_code, 400)
        self.assertEqual(projects.filter(moderator=self.student).count(), 2)
        assign_role(user=self.owner, role=Role.MODERATOR)
        self.assertRedirects(admin.post(address, {**fields, "replacement_id": self.owner.pk}), address)
        self.assertEqual(projects.filter(moderator=self.owner).count(), 2)
        self.assertEqual(projects.filter(archived_at__isnull=False).count(), 1)
        audit = AuditLog.objects.get(entity_type="account", entity_id=self.student.pk)
        self.assertEqual(audit.new_value, {"status": "closed", "moderator_id": self.owner.pk, "project_count": 2})

    def test_anonymize_only_after_confirmed_closure(self):
        admin = self.sign_in(self.admin)
        address = reverse("account_status", args=[self.owner.pk])
        change_name(self.owner.pk, "Новое имя")
        EmailOutbox.objects.create(to_address=self.owner.email, body="Письмо")
        EmailToken.objects.create(user=self.owner, purpose="reset", token_hash="a" * 64, expires_at=timezone.now())
        delete = {"action": "delete", "confirm": "yes"}
        self.assertEqual(admin.post(address, delete).status_code, 400)
        self.assertRedirects(admin.post(address, {"status": "closed", "reason": "departure"}), address)
        self.assertEqual(admin.post(address, {"action": "delete"}).status_code, 400)
        self.assertRedirects(admin.post(address, delete), reverse("account_search"))
        self.owner.refresh_from_db()
        self.assertEqual(self.owner.status, AccountStatus.DELETED)
        self.assertIsNone(self.owner.email)
        self.assertIsNone(self.owner.password_hash)
        self.assertIsNone(self.owner.full_name)
        self.assertEqual(get_user(self.owner.pk)["full_name"], "Удалённый пользователь")
        self.assertFalse(ProfileNameRevision.objects.filter(user=self.owner).exists())
        self.assertFalse(EmailOutbox.objects.exists())
        self.assertFalse(EmailToken.objects.exists())
        self.assertTrue(Project.objects.filter(pk=self.project.pk, author=self.owner).exists())
        self.assertTrue(AuditLog.objects.filter(entity_type="account", entity_id=self.owner.pk, action="delete").exists())
