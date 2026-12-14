from uuid import uuid4

from django.db import IntegrityError, connection, transaction
from django.test import TestCase
from django.utils import timezone

from modules.access.models import Department, DepartmentLevel
from modules.accounts.models import UserAccount
from modules.classes.models import StudyClass
from modules.projects.models import Project, Subject

from . import repository
from .models import GradeKind


def create_grade_fixture():
    department = Department.objects.get(level=DepartmentLevel.UNIVERSITY)
    author = UserAccount.objects.create(pd_consent_at=timezone.now(), status="active")
    classroom = StudyClass.objects.create(name="Класс для оценок", department=department, created_by=author)
    project = Project.objects.create(
        author=author, study_class=classroom, subject=Subject.objects.get(name="Информатика"),
        title="Проект", topic="Тема", description="Описание", file_key=uuid4().hex,
        file_name="test.docx", file_format="docx", file_size=4,
    )
    return author, classroom, project


class ModerationStorageTest(TestCase):
    def test_tables_and_seeded_settings(self):
        with connection.cursor() as cursor:
            cursor.execute("SELECT tablename FROM pg_tables WHERE schemaname = 'moderation'")
            self.assertTrue({"grade", "system_setting"}.issubset({name for (name,) in cursor.fetchall()}))
        self.assertEqual(repository.get_setting("catalog_min_rating"), "4.50")
        self.assertEqual(repository.get_setting("catalog_min_grades"), "2")
        self.assertEqual(repository.get_setting("project_lock_minutes"), "30")
        self.assertEqual(repository.get_setting("email_token_hours"), "24")

    def test_grade_constraints(self):
        person, _, project = create_grade_fixture()
        fields = {"author_id": person.pk, "project_id": project.pk, "kind": GradeKind.TEACHER}
        for value in (0, 6):
            with self.subTest(value=value), self.assertRaises(IntegrityError), transaction.atomic():
                repository.create_grade(**fields, value=value)
        grade = repository.create_grade(**fields, value=5)
        self.assertEqual(repository.find_grade(project.pk, person.pk).pk, grade.pk)
        with self.assertRaises(IntegrityError), transaction.atomic():
            repository.create_grade(**fields, value=4)
