from uuid import uuid4

from django.db import DatabaseError, IntegrityError, connection, transaction
from django.test import TestCase
from django.utils import timezone

from common.uploads import MAX_DOCUMENT_SIZE
from modules.access.models import Department, DepartmentLevel
from modules.accounts.models import UserAccount
from modules.classes.models import StudyClass

from . import repository
from .models import ProjectLike, ProjectStatus, Subject


class ProjectStorageTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        department = Department.objects.get(level=DepartmentLevel.UNIVERSITY)
        cls.author = UserAccount.objects.create(pd_consent_at=timezone.now(), status="active")
        cls.other = UserAccount.objects.create(pd_consent_at=timezone.now(), status="active")
        cls.study_class = StudyClass.objects.create(name="Класс А", department=department, created_by=cls.other)
        cls.subject = Subject.objects.get(name="Информатика")

    def make_project(self, **overrides):
        fields = {
            "author": self.author,
            "study_class": self.study_class,
            "subject": self.subject,
            "title": "Учебная работа",
            "topic": "Тема",
            "description": "Описание",
            "file_key": uuid4().hex,
            "file_name": "work.docx",
            "file_format": "docx",
            "file_size": 1024,
        }
        fields.update(overrides)
        return repository.create_project(**fields)

    def test_tables_and_subjects(self):
        with connection.cursor() as cursor:
            cursor.execute("SELECT tablename FROM pg_tables WHERE schemaname = 'projects'")
            self.assertEqual({row[0] for row in cursor.fetchall()}, {"project", "subject", "comment", "project_like"})
        self.assertIn("Математика", repository.subjects().values_list("name", flat=True))

    def test_latest_status_and_archive_are_independent(self):
        available = self.make_project(status=ProjectStatus.APPROVED)
        archived = self.make_project(status=ProjectStatus.APPROVED, archived_at=timezone.now())
        withdrawn = self.make_project(status=ProjectStatus.WITHDRAWN)
        pending = self.make_project()
        self.assertEqual(set(repository.published_projects().values_list("pk", flat=True)), {available.pk})
        self.assertEqual(set(repository.active_projects().values_list("pk", flat=True)), {available.pk, withdrawn.pk, pending.pk})
        self.assertIsNone(repository.find_active_project(archived.pk))

    def test_rejects_bad_formats_sizes_and_status(self):
        for fields in ({"file_format": "pdf"}, {"file_size": MAX_DOCUMENT_SIZE + 1}, {"status": "invalid"}):
            with self.subTest(fields=fields), self.assertRaises(IntegrityError), transaction.atomic():
                self.make_project(**fields)
        self.assertEqual(self.make_project(file_size=MAX_DOCUMENT_SIZE).file_size, MAX_DOCUMENT_SIZE)

    def test_no_duplicate_like_and_no_physical_delete(self):
        project = self.make_project()
        ProjectLike.objects.create(project=project, user=self.other)
        with self.assertRaises(IntegrityError), transaction.atomic():
            ProjectLike.objects.create(project=project, user=self.other)
        with self.assertRaises(DatabaseError) as error, transaction.atomic(), connection.cursor() as cursor:
            cursor.execute("DELETE FROM projects.project WHERE id = %s", (project.pk,))
        self.assertEqual(error.exception.__cause__.sqlstate, "42501")
        self.assertIsNotNone(repository.find_active_project(project.pk))
