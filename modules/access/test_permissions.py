from django.test import TestCase
from django.utils import timezone

from modules.accounts.models import UserAccount

from . import permissions
from .models import Department, DepartmentLevel, Role
from .repository import assign_role


class RolePermissionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        root = Department.objects.get(level=DepartmentLevel.UNIVERSITY)
        faculty = Department.objects.create(name="Факультет A", level=DepartmentLevel.FACULTY, parent=root)
        other = Department.objects.create(name="Факультет Б", level=DepartmentLevel.FACULTY, parent=root)
        cls.chair = Department.objects.create(name="Кафедра A", level=DepartmentLevel.CHAIR, parent=faculty)
        cls.other_chair = Department.objects.create(name="Кафедра Б", level=DepartmentLevel.CHAIR, parent=other)
        cls.mod = UserAccount.objects.create(pd_consent_at=timezone.now(), status="active")
        cls.admin = UserAccount.objects.create(pd_consent_at=timezone.now(), status="active")
        cls.teacher = UserAccount.objects.create(pd_consent_at=timezone.now(), status="active")
        cls.student = UserAccount.objects.create(pd_consent_at=timezone.now(), status="active")
        cls.manager = UserAccount.objects.create(pd_consent_at=timezone.now(), status="active")
        cls.chair_admin = UserAccount.objects.create(pd_consent_at=timezone.now(), status="active")
        assign_role(user=cls.mod, role=Role.MODERATOR, department=faculty)
        assign_role(user=cls.admin, role=Role.ADMIN, department=root)
        assign_role(user=cls.teacher, role=Role.TEACHER, department=faculty)
        assign_role(user=cls.manager, role=Role.MANAGER, department=faculty)
        assign_role(user=cls.chair_admin, role=Role.ADMIN, department=cls.chair)

    def test_faculty_scope_only_covers_its_own_chair(self):
        with self.assertNumQueries(1):
            self.assertTrue(permissions.is_moderator(self.mod.pk, self.chair.pk))
        self.assertFalse(permissions.is_moderator(self.mod.pk, self.other_chair.pk))
        self.assertFalse(permissions.is_moderator(self.mod.pk, None))

    def test_university_admin_covers_real_departments(self):
        self.assertTrue(permissions.has_role(self.admin.pk, Role.ADMIN, self.chair.pk))
        self.assertTrue(permissions.can_see_report(self.admin.pk, self.other_chair.pk))
        self.assertFalse(permissions.has_role(self.admin.pk, Role.ADMIN, 99999))

    def test_chair_admin_can_moderate_within_chair(self):
        self.assertTrue(permissions.is_moderator(self.chair_admin.pk, self.chair.pk))
        self.assertFalse(permissions.is_moderator(self.chair_admin.pk, self.other_chair.pk))
        self.assertFalse(permissions.has_role(self.chair_admin.pk, Role.MODERATOR, self.chair.pk))
        self.assertFalse(permissions.has_role(self.chair_admin.pk, Role.ADMIN, self.chair.parent_id))

    def test_manager_can_see_only_own_reports(self):
        self.assertTrue(permissions.can_see_report(self.manager.pk, self.chair.pk))
        self.assertFalse(permissions.can_see_report(self.manager.pk, self.other_chair.pk))

    def test_personal_data_requires_admin_or_current_teacher(self):
        self.assertTrue(permissions.can_see_personal_data(self.admin.pk, self.chair.pk))
        self.assertTrue(permissions.can_see_personal_data(self.teacher.pk, self.chair.pk, teaches_student=True))
        self.assertFalse(permissions.can_see_personal_data(self.teacher.pk, self.other_chair.pk, teaches_student=True))
        self.assertFalse(permissions.can_see_personal_data(self.teacher.pk, self.chair.pk))
        self.assertFalse(permissions.can_see_personal_data(self.mod.pk, self.chair.pk, teaches_student=True))

    def test_no_role_defaults_to_deny(self):
        self.assertFalse(permissions.has_role(self.student.pk, Role.TEACHER, self.chair.pk))
        self.assertFalse(permissions.is_moderator(self.student.pk, self.chair.pk))
        self.assertFalse(permissions.can_see_report(self.student.pk, self.chair.pk))
        self.assertFalse(permissions.can_see_personal_data(self.student.pk, self.chair.pk, teaches_student=True))
