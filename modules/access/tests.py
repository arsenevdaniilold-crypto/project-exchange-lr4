"""Проверки схемы подразделений, групп и ролей."""

from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import IntegrityError, connection, transaction
from django.test import TestCase

from modules.access.models import Department, DepartmentLevel, Role, UserRole
from modules.access.repository import assign_role


class AccessStorageTests(TestCase):
    def test_tables_and_seed_university(self):
        with connection.cursor() as cursor:
            cursor.execute("SELECT tablename FROM pg_tables WHERE schemaname = 'access_control'")
            self.assertEqual({row[0] for row in cursor.fetchall()}, {"department", "study_group", "user_role"})
        self.assertEqual(Department.objects.get(level=DepartmentLevel.UNIVERSITY).name, "Югорский государственный университет")

    def test_hierarchy_and_second_university_are_validated_in_postgres(self):
        root = Department.objects.get(level=DepartmentLevel.UNIVERSITY)
        faculty = Department.objects.create(name="Факультет", level=DepartmentLevel.FACULTY, parent=root)
        self.assertIsNotNone(Department.objects.create(name="Кафедра", level=DepartmentLevel.CHAIR, parent=faculty).pk)
        attempts = (
            (DepartmentLevel.UNIVERSITY, None),
            (DepartmentLevel.CHAIR, None),
            (DepartmentLevel.CHAIR, root),
            (DepartmentLevel.FACULTY, faculty),
        )
        for level, parent in attempts:
            with self.subTest(level=level, parent=parent), self.assertRaises(IntegrityError), transaction.atomic():
                Department.objects.create(name="Ошибка", level=level, parent=parent)

    @patch.dict("os.environ", {"LR4_INITIAL_ADMIN_PASSWORD": "LocalTestPass123"})
    def test_bootstrap_initial_admin_and_reject_duplicate_assignment(self):
        call_command(
            "bootstrap_admin", email="administrator@example.test",
            name="Тестовый администратор", consent_confirmed=True, verbosity=0,
        )
        role = UserRole.objects.get(role=Role.ADMIN, department__isnull=True)
        self.assertEqual(role.user.email, "administrator@example.test")
        self.assertTrue(role.user.password_hash.startswith("bcrypt_sha256$"))
        with self.assertRaises(IntegrityError), transaction.atomic():
            assign_role(user=role.user, role=Role.ADMIN)
        root = Department.objects.get(level=DepartmentLevel.UNIVERSITY)
        teacher = assign_role(user=role.user, role=Role.TEACHER, department=root)
        self.assertIsNone(teacher.department_id)
        with self.assertRaises(IntegrityError), transaction.atomic():
            assign_role(user=role.user, role=Role.ADMIN, department=root)
        with self.assertRaises(IntegrityError), transaction.atomic():
            UserRole.objects.create(user=role.user, role=Role.ADMIN, department=root)
        faculty = Department.objects.create(name="Факультет", level=DepartmentLevel.FACULTY, parent=root)
        other = Department.objects.create(name="Другой факультет", level=DepartmentLevel.FACULTY, parent=root)
        assign_role(user=role.user, role=Role.MODERATOR, department=faculty)
        assign_role(user=role.user, role=Role.MODERATOR, department=other)
        with self.assertRaises(IntegrityError), transaction.atomic():
            assign_role(user=role.user, role=Role.MODERATOR, department=faculty)
        with self.assertRaisesMessage(CommandError, "Первый администратор уже создан"):
            call_command(
                "bootstrap_admin", email="another@example.test",
                name="Другой администратор", consent_confirmed=True, verbosity=0,
            )
