from django.conf import settings
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from modules.access.models import Department, DepartmentLevel, Role
from modules.access.repository import assign_role
from modules.accounts.models import UserAccount
from modules.audit.models import AuditLog
from modules.accounts.repository import issue_session
from modules.classes.models import StudyClass


class DepartmentStructureTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.root = Department.objects.get(level=DepartmentLevel.UNIVERSITY)
        cls.faculty = Department.objects.create(name="Факультет", level=DepartmentLevel.FACULTY, parent=cls.root)
        cls.admin, cls.local_admin, cls.teacher = [
            UserAccount.objects.create(status="active", pd_consent_at=timezone.now()) for _ in range(3)
        ]
        assign_role(user=cls.admin, role=Role.ADMIN)
        assign_role(user=cls.local_admin, role=Role.ADMIN, department=cls.faculty)
        assign_role(user=cls.teacher, role=Role.TEACHER, department=cls.faculty)

    def signed_in(self, user):
        client = Client()
        _, token = issue_session(user=user, ip="127.0.0.1")
        client.cookies[settings.SESSION_COOKIE_NAME] = token
        return client

    def add_chair(self, admin):
        address = reverse("department_tree")
        self.assertRedirects(admin.post(address, {"parent_id": self.faculty.pk, "name": "Кафедра разработки"}), address)
        return Department.objects.get(name="Кафедра разработки", parent=self.faculty, level=DepartmentLevel.CHAIR)

    def test_create_and_rename_present_in_live_selection(self):
        address = reverse("department_tree")
        admin = self.signed_in(self.admin)
        local_admin = self.signed_in(self.local_admin)
        teacher = self.signed_in(self.teacher)
        self.assertNotContains(teacher.get(reverse("class_create")), "Кафедра разработки")
        self.assertEqual(local_admin.post(address, {"parent_id": self.faculty.pk, "name": "Чужая кафедра"}).status_code, 403)
        chair = self.add_chair(admin)
        self.assertContains(admin.get(address), chair.name)
        self.assertContains(teacher.get(reverse("class_create")), chair.name)
        edit = reverse("department_editor", args=[chair.pk])
        self.assertEqual(local_admin.post(edit, {"action": "rename", "name": "Попытка"}).status_code, 403)
        self.assertRedirects(admin.post(edit, {"action": "rename", "name": "Кафедра вычислений"}), address)
        self.assertContains(teacher.get(reverse("class_create")), "Кафедра вычислений")
        self.assertRedirects(admin.post(edit, {"action": "delete"}), address)
        self.assertFalse(Department.objects.filter(pk=chair.pk).exists())
        self.assertCountEqual(AuditLog.objects.filter(entity_type="department", entity_id=chair.pk)
                              .values_list("action", flat=True), ["create", "update", "delete"])

    def test_delete_is_rejected_if_users_or_classes_exist(self):
        admin = self.signed_in(self.admin)
        chair = self.add_chair(admin)
        edit = reverse("department_editor", args=[chair.pk])
        UserAccount.objects.filter(pk=self.teacher.pk).update(department_id=chair.pk)
        self.assertContains(admin.post(edit, {"action": "delete"}), "В подразделении есть пользователи", status_code=400)
        UserAccount.objects.filter(pk=self.teacher.pk).update(department_id=None)
        StudyClass.objects.create(name="Учебный класс", department=chair, created_by=self.teacher)
        self.assertContains(admin.post(edit, {"action": "delete"}), "С подразделением связаны классы", status_code=400)
        self.assertTrue(Department.objects.filter(pk=chair.pk).exists())
