from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from queue import Queue
from time import monotonic, sleep
from uuid import uuid4

from django.core.exceptions import ValidationError
from django.db import connection, connections, transaction
from django.test import TestCase, TransactionTestCase
from django.utils import timezone

from modules.access.models import Department, DepartmentLevel
from modules.accounts.models import UserAccount
from modules.classes.models import StudyClass

from . import moderation_api as projects
from .models import BestMark, Project, ProjectStatus, Subject


def create_fixture():
    department, _ = Department.objects.get_or_create(
        level=DepartmentLevel.UNIVERSITY, defaults={"name": "Университет"},
    )
    subject, _ = Subject.objects.get_or_create(name="Информатика")
    author = UserAccount.objects.create(pd_consent_at=timezone.now(), status="active")
    classroom = StudyClass.objects.create(name="Класс для модерации", department=department, created_by=author)
    project = Project.objects.create(
        author=author, study_class=classroom, subject=subject, title="Проект", topic="Тема", description="Описание",
        file_key=uuid4().hex, file_name="test.docx", file_format="docx", file_size=4,
    )
    return author, classroom, project


class ProjectModerationApiTests(TestCase):
    def test_change_only_expected_status(self):
        author, _, project = create_fixture()
        fields = {"project_id": project.pk, "moderator_id": author.pk}
        projects.change_status(**fields, expected_status=ProjectStatus.PENDING, status=ProjectStatus.APPROVED)
        project.refresh_from_db()
        self.assertEqual(project.status, ProjectStatus.APPROVED)
        with self.assertRaises(projects.ProjectChanged):
            projects.change_status(**fields, expected_status=ProjectStatus.PENDING, status=ProjectStatus.APPROVED)
        with self.assertRaises(ValidationError):
            projects.change_status(**fields, expected_status=ProjectStatus.APPROVED, status=ProjectStatus.WITHDRAWN)
        Project.objects.filter(pk=project.pk).update(archived_at=timezone.now())
        with self.assertRaises(projects.ProjectChanged):
            projects.change_status(**fields, expected_status=ProjectStatus.APPROVED,
                                   status=ProjectStatus.WITHDRAWN, reason="Причина снятия")

    def test_rejection_withdrawal_and_outer_rollback(self):
        author, _, project = create_fixture()
        fields = {"project_id": project.pk, "moderator_id": author.pk}
        with self.assertRaises(RuntimeError), transaction.atomic():
            projects.change_status(**fields, expected_status=ProjectStatus.PENDING,
                                   status=ProjectStatus.REJECTED, reason="Требуется доработка.")
            raise RuntimeError("Искусственный откат.")
        project.refresh_from_db()
        self.assertEqual(project.status, ProjectStatus.PENDING)
        projects.change_status(**fields, expected_status=ProjectStatus.PENDING,
                               status=ProjectStatus.REJECTED, reason="Требуется доработка.")
        project.refresh_from_db()
        self.assertEqual(project.status, ProjectStatus.REJECTED)
        with self.assertRaises(ValidationError):
            projects.change_status(**fields, expected_status=ProjectStatus.REJECTED, status=ProjectStatus.APPROVED)
        author, _, published = create_fixture()
        fields = {"project_id": published.pk, "moderator_id": author.pk}
        projects.change_status(**fields, expected_status=ProjectStatus.PENDING, status=ProjectStatus.APPROVED)
        projects.change_status(**fields, expected_status=ProjectStatus.APPROVED,
                               status=ProjectStatus.WITHDRAWN, reason="Причина снятия.")
        published.refresh_from_db()
        self.assertEqual((published.status, published.status_reason), (ProjectStatus.WITHDRAWN, "Причина снятия."))

    def test_updates_rating_mark_comment_and_assignee(self):
        author, _, project = create_fixture()
        another = UserAccount.objects.create(pd_consent_at=timezone.now(), status="active")
        projects.change_status(project_id=project.pk, moderator_id=author.pk,
                               expected_status=ProjectStatus.PENDING, status=ProjectStatus.APPROVED)
        projects.set_rating(project.pk, Decimal("3.665"))
        projects.set_best_mark(project.pk, BestMark.MODERATOR)
        self.assertEqual(projects.add_comment(project.pk, author.pk, " Отзыв ").body, "Отзыв")
        self.assertEqual(projects.reassign_moderator(author.pk, another.pk), 1)
        project.refresh_from_db()
        self.assertEqual((project.rating, project.best_mark, project.moderator_id),
                         (Decimal("3.67"), BestMark.MODERATOR, another.pk))


class ModerationRowLockTest(TransactionTestCase):
    def test_second_reader_waits_until_commit(self):
        author, classroom, project = create_fixture()
        self.addCleanup(author.delete)
        self.addCleanup(classroom.delete)
        self.addCleanup(project.delete)
        waiting_pid = Queue()

        def lock_in_another_transaction():
            try:
                with transaction.atomic():
                    with connection.cursor() as cursor:
                        cursor.execute("SELECT pg_backend_pid()")
                        waiting_pid.put(cursor.fetchone()[0])
                    return projects.get_for_update(project.pk).pk
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=1) as executor:
            with transaction.atomic():
                self.assertEqual(projects.get_for_update(project.pk).pk, project.pk)
                pending = executor.submit(lock_in_another_transaction)
                pid = waiting_pid.get(timeout=5)
                deadline = monotonic() + 5
                with connection.cursor() as cursor:
                    while monotonic() < deadline and not pending.done():
                        cursor.execute("SELECT pg_backend_pid() = ANY(pg_blocking_pids(%s))", (pid,))
                        if cursor.fetchone()[0]:
                            break
                        sleep(0.01)
                    else:
                        self.fail("Второй запрос не ожидал блокировку проекта.")
            self.assertEqual(pending.result(timeout=5), project.pk)
