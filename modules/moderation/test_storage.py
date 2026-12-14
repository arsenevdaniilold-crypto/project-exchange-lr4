from django.db import IntegrityError, connection, transaction
from django.test import TestCase

from modules.projects.test_moderation_api import create_fixture

from . import repository
from .models import GradeKind


class ModerationStorageTest(TestCase):
    def test_tables_and_seeded_settings(self):
        with connection.cursor() as cursor:
            cursor.execute("SELECT tablename FROM pg_tables WHERE schemaname = 'moderation'")
            self.assertEqual({name for (name,) in cursor.fetchall()}, {"grade", "system_setting"})
        self.assertEqual(repository.get_setting("catalog_min_rating"), "4.50")
        self.assertEqual(repository.get_setting("catalog_min_grades"), "2")
        self.assertEqual(repository.get_setting("project_lock_minutes"), "30")
        self.assertEqual(repository.get_setting("email_token_hours"), "24")

    def test_grade_constraints(self):
        person, _, project = create_fixture()
        fields = {"author_id": person.pk, "project_id": project.pk, "kind": GradeKind.TEACHER}
        for value in (0, 6):
            with self.subTest(value=value), self.assertRaises(IntegrityError), transaction.atomic():
                repository.create_grade(**fields, value=value)
        grade = repository.create_grade(**fields, value=5)
        self.assertEqual(repository.find_grade(project.pk, person.pk).pk, grade.pk)
        with self.assertRaises(IntegrityError), transaction.atomic():
            repository.create_grade(**fields, value=4)
