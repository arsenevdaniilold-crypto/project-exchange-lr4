from django.conf import settings
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from modules.access.models import Department, DepartmentLevel, StudyGroup
from modules.accounts.models import ProfileNameRevision, UserAccount
from modules.accounts.repository import issue_session
from modules.audit.models import AuditLog


class ProfileTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        root = Department.objects.get(level=DepartmentLevel.UNIVERSITY)
        faculty = Department.objects.create(name="Факультет", level=DepartmentLevel.FACULTY, parent=root)
        cls.chair = Department.objects.create(name="Кафедра технологий", level=DepartmentLevel.CHAIR, parent=faculty)
        cls.group = StudyGroup.objects.create(name="ИТ-38", ad_dn="cn=it-38,dc=example", department=cls.chair)
        cls.student = UserAccount.objects.create(email="student@example.test", status="active",
                                                  full_name="Прежнее Имя", pd_consent_at=timezone.now(),
                                                  department_id=cls.chair.pk, group_id=cls.group.pk)
        cls.other = UserAccount.objects.create(email="other@example.test", status="active",
                                                full_name="Чужой Студент", pd_consent_at=timezone.now())

    def setUp(self):
        self.profile = reverse("profile")
        _, token = issue_session(user=self.student, ip="127.0.0.1")
        self.client.cookies[settings.SESSION_COOKIE_NAME] = token

    def test_self_profile_updates_name_and_keeps_affiliation(self):
        response = self.client.get(self.profile)
        self.assertContains(response, self.student.email)
        self.assertContains(response, self.chair.name)
        self.assertContains(response, self.group.name)
        self.assertRedirects(self.client.post(self.profile, {
            "full_name": "Новое Имя", "email": self.other.email, "department_id": "", "group_id": "",
        }), self.profile)
        self.assertContains(self.client.get(reverse("home")), f'href="{self.profile}">Новое Имя</a>')
        self.student.refresh_from_db()
        self.assertEqual(self.student.email, "student@example.test")
        self.assertEqual((self.student.department_id, self.student.group_id), (self.chair.pk, self.group.pk))
        revision = ProfileNameRevision.objects.get(user=self.student)
        self.assertEqual((revision.previous_name, revision.current_name), ("Прежнее Имя", "Новое Имя"))
        audit = AuditLog.objects.get(entity_type="account", entity_id=self.student.pk)
        self.assertEqual(audit.new_value, {"profile_name_revision_id": revision.pk})

    def test_other_profile_is_forbidden(self):
        address = reverse("profile_by_id", args=[self.other.pk])
        self.assertEqual(self.client.get(address).status_code, 403)
        self.assertEqual(self.client.post(address, {"full_name": "Подмена"}).status_code, 403)
        self.assertFalse(ProfileNameRevision.objects.exists())
