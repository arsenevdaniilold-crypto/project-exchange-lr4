from django.conf import settings
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from modules.access.models import Department, DepartmentLevel, Role, UserRole
from modules.access.permissions import has_role
from modules.access.repository import assign_role
from modules.accounts.models import UserAccount
from modules.accounts.repository import issue_session
from modules.audit.models import AuditLog


class RoleAdminTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.root = Department.objects.get(level=DepartmentLevel.UNIVERSITY)
        cls.faculty = Department.objects.create(name="Свой факультет", level=DepartmentLevel.FACULTY, parent=cls.root)
        cls.other = Department.objects.create(name="Другой факультет", level=DepartmentLevel.FACULTY, parent=cls.root)
        cls.chair = Department.objects.create(name="Кафедра", level=DepartmentLevel.CHAIR, parent=cls.faculty)
        cls.admin = UserAccount.objects.create(status="active", pd_consent_at=timezone.now(), email="admin@example.test")
        cls.local_admin = UserAccount.objects.create(status="active", pd_consent_at=timezone.now(),
                                                     department_id=cls.faculty.pk, email="faculty@example.test")
        cls.student = UserAccount.objects.create(status="active", pd_consent_at=timezone.now(),
                                                 department_id=cls.chair.pk, email="student@example.test")
        assign_role(user=cls.admin, role=Role.ADMIN)
        assign_role(user=cls.local_admin, role=Role.ADMIN, department=cls.faculty)

    def sign_in(self, user):
        client = Client()
        _, token = issue_session(user=user, ip="127.0.0.1")
        client.cookies[settings.SESSION_COOKIE_NAME] = token
        return client

    def test_scoped_search_grant_and_revoke(self):
        local = self.sign_in(self.local_admin)
        target = reverse("account_roles", args=[self.student.pk])
        self.assertRedirects(local.post(reverse("account_search"), {"email": self.student.email}), target)
        self.assertEqual(self.sign_in(self.student).get(target).status_code, 403)
        grant = {"action": "grant", "role": Role.TEACHER, "department_id": self.chair.pk}
        self.assertEqual(local.post(target, {**grant, "department_id": self.other.pk}).status_code, 403)
        self.assertEqual(local.post(target, {**grant, "department_id": self.root.pk}).status_code, 403)
        self.assertRedirects(local.post(target, grant), target)
        self.assertRedirects(local.post(target, grant), target)
        self.assertTrue(has_role(self.student.pk, Role.TEACHER, self.chair.pk))
        assignment = UserRole.objects.get(user=self.student, role=Role.TEACHER)
        self.assertRedirects(local.post(target, {"action": "revoke", "assignment_id": assignment.pk}), target)
        self.assertFalse(has_role(self.student.pk, Role.TEACHER, self.chair.pk))
        self.assertCountEqual(AuditLog.objects.filter(entity_type="role", entity_id=assignment.pk, user=self.local_admin)
                              .values_list("action", flat=True), ["create", "delete"])
        outside = assign_role(user=self.student, role=Role.TEACHER, department=self.other)
        self.assertNotContains(local.get(target), self.other.name)
        self.assertEqual(local.post(target, {"action": "revoke", "assignment_id": outside.pk}).status_code, 403)
        self.assertTrue(UserRole.objects.filter(pk=outside.pk).exists())

    def test_last_admin_and_large_number_of_moderators(self):
        admin = self.sign_in(self.admin)
        own = reverse("account_roles", args=[self.admin.pk])
        last_role = UserRole.objects.get(user=self.admin, role=Role.ADMIN)
        response = admin.post(own, {"action": "revoke", "assignment_id": last_role.pk})
        self.assertContains(response, "последнего действующего администратора", status_code=400)
        people = UserAccount.objects.bulk_create(
            UserAccount(status="active", pd_consent_at=timezone.now(), department_id=self.chair.pk) for _ in range(25)
        )
        for person in people:
            target = reverse("account_roles", args=[person.pk])
            self.assertEqual(admin.post(target, {
                "action": "grant", "role": Role.MODERATOR, "department_id": self.chair.pk,
            }).status_code, 302)
        self.assertEqual(UserRole.objects.filter(role=Role.MODERATOR, department=self.chair).count(), 25)
