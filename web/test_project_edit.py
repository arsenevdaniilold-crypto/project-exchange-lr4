from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch

from django.conf import settings
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from modules.access.models import Department, DepartmentLevel, Role
from modules.access.repository import assign_role
from modules.accounts.models import UserAccount
from modules.accounts.repository import issue_session
from modules.audit.models import AuditLog
from modules.moderation.models import SystemSetting
from modules.moderation.test_storage import create_grade_fixture
from modules.notifications.models import Notification, NotificationType
from modules.projects.models import ProjectRevision, ProjectStatus, Subject


class ProjectEditTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.author, classroom, cls.project = create_grade_fixture()
        cls.author.full_name, cls.author.email = "Автор Работы", "author@example.test"
        cls.author.save(update_fields=["full_name", "email"])
        cls.moderator = UserAccount.objects.create(pd_consent_at=timezone.now(), status="active")
        assign_role(user=cls.moderator, role=Role.MODERATOR, department=classroom.department)
        outside = Department.objects.create(name="Другой факультет", level=DepartmentLevel.FACULTY,
                                            parent=classroom.department)
        cls.outside = UserAccount.objects.create(pd_consent_at=timezone.now(), status="active")
        assign_role(user=cls.outside, role=Role.MODERATOR, department=outside)

    def setUp(self):
        self.detail = reverse("project_detail", args=[self.project.pk])
        self.edit = reverse("project_edit", args=[self.project.pk])
        self.history = reverse("project_history", args=[self.project.pk])
        self.fields = {"subject_id": self.project.subject_id, "title": "Изменённый проект",
                       "topic": self.project.topic, "description": self.project.description}

    def sign_in(self, user):
        client = Client()
        _, token = issue_session(user=user, ip="127.0.0.1")
        client.cookies[settings.SESSION_COOKIE_NAME] = token
        return client

    def start(self, client):
        self.assertRedirects(client.post(self.edit, {"action": "start"}), self.edit)
        return client.get(self.edit).context["form"]["lock_key"].value()

    def test_concurrent_edit_history_and_author_notice(self):
        author = self.sign_in(self.author)
        moderator = self.sign_in(self.moderator)
        self.assertEqual(self.sign_in(self.outside).post(self.edit, {"action": "start"}).status_code, 403)
        reader_response = author.get(self.edit)
        self.assertEqual(reader_response.status_code, 409)
        self.project.refresh_from_db()
        self.assertIsNone(self.project.locked_by_id)
        lock_key = self.start(author)
        conflict = moderator.post(self.edit, {"action": "start"})
        self.assertContains(conflict, "Автор Работы", status_code=409)
        self.assertNotContains(conflict, "Сохранить", status_code=409)
        self.assertEqual(moderator.post(self.edit, {**self.fields, "action": "save", "lock_key": lock_key}).status_code, 409)
        self.assertRedirects(author.post(self.edit, {**self.fields, "action": "save", "lock_key": lock_key}), self.detail)
        self.project.refresh_from_db()
        self.assertEqual(self.project.title, self.fields["title"])
        self.assertEqual(self.project.file_name, "test.docx")
        self.assertIsNone(self.project.locked_by_id)
        revision = ProjectRevision.objects.get(project=self.project)
        self.assertEqual(revision.previous_values, {"title": "Проект"})
        self.assertEqual(revision.current_values, {"title": self.fields["title"]})
        self.assertEqual(AuditLog.objects.get(entity_type="project", entity_id=self.project.pk).new_value,
                         {"revision_id": revision.pk})
        self.assertEqual(author.get(self.history).status_code, 403)
        self.assertContains(moderator.get(self.history), "Изменённый проект")
        self.assertFalse(Notification.objects.exists())

        other = Subject.objects.get(name="Математика")
        self.project.status = ProjectStatus.APPROVED
        self.project.save(update_fields=["status"])
        self.assertEqual(author.post(self.edit, {"action": "start"}).status_code, 403)
        lock_key = self.start(moderator)
        self.assertRedirects(moderator.post(self.edit, {
            **self.fields, "subject_id": other.pk, "action": "save", "lock_key": lock_key,
        }), self.detail)
        self.assertContains(moderator.get(self.history), "Математика")
        self.assertTrue(Notification.objects.filter(project=self.project, recipient=self.author,
                                                    type=NotificationType.PROJECT_UPDATED).exists())
        self.assertContains(author.get(reverse("cabinet")), "Данные проекта обновлены")

    def test_expired_lock_and_previous_tab_cannot_overwrite_project(self):
        author = self.sign_in(self.author)
        moderator = self.sign_in(self.moderator)
        SystemSetting.objects.filter(pk="project_lock_minutes").update(value="10")
        old_key = self.start(author)
        self.project.refresh_from_db()
        acquired = self.project.locked_at
        with patch("modules.projects.editing.timezone", SimpleNamespace(now=lambda: acquired + timedelta(minutes=9))):
            self.assertEqual(moderator.post(self.edit, {"action": "start"}).status_code, 409)
        with patch("modules.projects.editing.timezone", SimpleNamespace(now=lambda: acquired + timedelta(minutes=10))):
            new_key = self.start(moderator)
            self.assertEqual(author.post(self.edit, {
                **self.fields, "action": "save", "lock_key": old_key,
            }).status_code, 409)
            self.assertRedirects(moderator.post(self.edit, {"action": "cancel", "lock_key": new_key}), self.detail)
        first_tab = self.start(author)
        second_tab = self.start(author)
        self.assertEqual(author.post(self.edit, {
            **self.fields, "action": "save", "lock_key": first_tab,
        }).status_code, 409)
        self.assertRedirects(author.post(self.edit, {"action": "cancel", "lock_key": second_tab}), self.detail)
        self.project.refresh_from_db()
        self.assertEqual(self.project.title, "Проект")
        self.assertIsNone(self.project.locked_at)

    def test_activity_extends_lock_without_changing_edit_token(self):
        author = self.sign_in(self.author)
        moderator = self.sign_in(self.moderator)
        lock_key = self.start(author)
        self.project.refresh_from_db()
        acquired = self.project.locked_at
        renewal = {"action": "renew", "lock_key": lock_key}
        with patch("modules.projects.editing.timezone", SimpleNamespace(now=lambda: acquired + timedelta(minutes=29))):
            self.assertEqual(moderator.post(self.edit, renewal).status_code, 409)
            self.assertEqual(author.post(self.edit, renewal).status_code, 204)
        with patch("modules.projects.editing.timezone", SimpleNamespace(now=lambda: acquired + timedelta(minutes=31))):
            self.assertEqual(moderator.post(self.edit, {"action": "start"}).status_code, 409)
            self.assertRedirects(author.post(self.edit, {**self.fields, "action": "save", "lock_key": lock_key}),
                                 self.detail)
