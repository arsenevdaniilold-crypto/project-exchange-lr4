from pathlib import Path
from unittest.mock import Mock, patch

from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import OperationalError, connection
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from integrations.storage import IFileStorage, StorageUnavailable
from modules.access.models import Department, DepartmentLevel, Role
from modules.access.repository import assign_role
from modules.accounts.models import UserAccount
from modules.accounts.repository import issue_session
from modules.audit.models import AuditLog, ErrorLog
from modules.classes.models import ClassMember, MembershipRole, StudyClass
from modules.notifications.models import EmailOutbox, Notification
from modules.projects.models import Project, ProjectStatus, Subject
from modules.projects.upload import _save_project


FIXTURE = Path(settings.BASE_DIR, "common", "fixtures", "sample.docx")


class ProjectUploadTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        root = Department.objects.get(level=DepartmentLevel.UNIVERSITY)
        faculty = Department.objects.create(name="Факультет", level=DepartmentLevel.FACULTY, parent=root)
        cls.student = UserAccount.objects.create(email="student@example.test", pd_consent_at=timezone.now(), status="active")
        moderator = UserAccount.objects.create(email="moderator@example.test", pd_consent_at=timezone.now(), status="active")
        assign_role(user=moderator, role=Role.MODERATOR, department=faculty)
        cls.moderator = moderator
        cls.classroom = StudyClass.objects.create(name="Класс А", department=faculty, created_by=moderator)
        cls.foreign = StudyClass.objects.create(name="Класс Б", department=faculty, created_by=moderator)
        ClassMember.objects.create(study_class=cls.classroom, user=cls.student, member_role=MembershipRole.STUDENT)
        cls.subject = Subject.objects.get(name="Информатика")

    def setUp(self):
        _, token = issue_session(user=self.student, ip="127.0.0.1")
        self.client.cookies[settings.SESSION_COOKIE_NAME] = token
        self.storage = Mock(spec=IFileStorage)
        patcher = patch("modules.projects.upload.storage_from_environment", return_value=self.storage)
        patcher.start()
        self.addCleanup(patcher.stop)

    def post_upload(self, **overrides):
        fields = {
            "class_id": self.classroom.pk, "subject_id": self.subject.pk,
            "title": "Проект из теста", "topic": "Тема", "description": "Описание",
            "attachment": SimpleUploadedFile("work.docx", FIXTURE.read_bytes()),
        }
        fields.update(overrides)
        return self.client.post(reverse("project_upload"), fields)

    def test_saves_pending_and_notifies_moderator_in_transaction(self):
        response = self.post_upload()
        self.assertContains(response, "Ожидает модерации", status_code=201)
        cabinet = self.client.get(reverse("cabinet"))
        self.assertContains(cabinet, "Проект из теста")
        self.assertContains(cabinet, "Ожидает модерации")
        project = Project.objects.get(status=ProjectStatus.PENDING)
        self.assertEqual(project.author_id, self.student.pk)
        self.assertEqual(project.file_name, "work.docx")
        self.assertEqual(self.storage.put.call_args.args[0], project.file_key)
        self.assertNotIn("work", project.file_key)
        notice = Notification.objects.get(project=project)
        self.assertEqual(notice.recipient_id, self.moderator.pk)
        self.assertTrue(EmailOutbox.objects.filter(notification=notice).exists())
        self.assertEqual(AuditLog.objects.get(entity_type="project").new_value["status"], "pending")

    def test_foreign_class_is_forbidden(self):
        self.assertEqual(self.post_upload(class_id=self.foreign.pk).status_code, 403)
        self.storage.put.assert_not_called()
        self.assertFalse(Project.objects.exists())

    def test_invalid_upload_never_reaches_storage(self):
        bad = SimpleUploadedFile("work.docx", b"no Office document")
        self.assertEqual(self.post_upload(attachment=bad).status_code, 400)
        self.storage.put.assert_not_called()

    def test_unavailable_storage_records_error(self):
        self.storage.put.side_effect = StorageUnavailable
        response = self.post_upload()
        self.assertContains(response, "Хранилище недоступно", status_code=503)
        self.assertFalse(Project.objects.exists())
        self.assertTrue(ErrorLog.objects.filter(source="storage", user_id=self.student.pk).exists())

    def test_real_sql_error_rolls_back_project_and_deletes_object(self):
        def fail_on_database(**data):
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1 / 0")

        with patch("modules.projects.upload.record", side_effect=fail_on_database):
            response = self.post_upload()
        self.assertContains(response, "Не удалось сохранить проект", status_code=503)
        self.storage.delete.assert_called_once_with(self.storage.put.call_args.args[0])
        self.assertFalse(Project.objects.exists())
        self.assertFalse(Notification.objects.exists())
        self.assertFalse(EmailOutbox.objects.exists())
        self.assertTrue(ErrorLog.objects.filter(source="projects", user_id=self.student.pk).exists())

    def test_removed_membership_after_put_deletes_unattached_object(self):
        self.storage.put.side_effect = lambda *args: ClassMember.objects.filter(
            study_class=self.classroom, user=self.student,
        ).delete()
        self.assertEqual(self.post_upload().status_code, 403)
        self.storage.delete.assert_called_once_with(self.storage.put.call_args.args[0])
        self.assertFalse(Project.objects.exists())

    @override_settings(PROJECT_UPLOAD_DAILY_LIMIT=1)
    def test_quota_filled_after_put_deletes_unattached_object(self):
        def finish_other_upload(*args):
            Project.objects.create(
                author=self.student, study_class=self.classroom, subject=self.subject, title="Другая загрузка",
                topic="Тема", description="Описание", file_key="other", file_name="other.docx", file_format="docx",
                file_size=1024,
            )

        self.storage.put.side_effect = finish_other_upload
        self.assertEqual(self.post_upload().status_code, 429)
        self.storage.delete.assert_called_once_with(self.storage.put.call_args.args[0])
        self.assertEqual(Project.objects.count(), 1)

    def test_connection_error_after_save_does_not_remove_linked_object(self):
        def save_then_lose_response(**fields):
            _save_project(**fields)
            raise OperationalError("test commit response lost")

        with patch("modules.projects.upload._save_project", side_effect=save_then_lose_response):
            response = self.post_upload()
        self.assertEqual(response.status_code, 503)
        self.storage.delete.assert_not_called()
        self.assertTrue(Project.objects.filter(file_key=self.storage.put.call_args.args[0]).exists())
