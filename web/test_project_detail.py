from contextlib import contextmanager
from io import BytesIO
from unittest.mock import patch

from django.conf import settings
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from integrations.storage import ObjectNotFound, StorageUnavailable
from modules.access.models import Department, DepartmentLevel, Role
from modules.access.repository import assign_role
from modules.accounts.models import UserAccount
from modules.accounts.repository import issue_session
from modules.classes.models import ClassMember, MembershipRole, StudyClass
from modules.projects.models import Project, ProjectStatus, Subject
from modules.projects.permissions import can_edit_project


class ProjectDetailTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        root = Department.objects.get(level=DepartmentLevel.UNIVERSITY)
        faculty = Department.objects.create(name="Факультет", level=DepartmentLevel.FACULTY, parent=root)
        outside = Department.objects.create(name="Другой факультет", level=DepartmentLevel.FACULTY, parent=root)
        cls.owner, cls.visitor, cls.teacher, cls.other_teacher, cls.moderator, cls.other_moderator = (
            UserAccount.objects.create(status="active", pd_consent_at=timezone.now()) for _ in range(6)
        )
        for teacher in (cls.teacher, cls.other_teacher):
            assign_role(user=teacher, role=Role.TEACHER, department=faculty)
        assign_role(user=cls.moderator, role=Role.MODERATOR, department=faculty)
        assign_role(user=cls.other_moderator, role=Role.MODERATOR, department=outside)
        classroom = StudyClass.objects.create(name="Первый класс", department=faculty, created_by=cls.teacher)
        other = StudyClass.objects.create(name="Другой класс", department=faculty, created_by=cls.other_teacher)
        ClassMember.objects.create(study_class=classroom, user=cls.teacher, member_role=MembershipRole.TEACHER)
        ClassMember.objects.create(study_class=other, user=cls.other_teacher, member_role=MembershipRole.TEACHER)
        ClassMember.objects.create(study_class=other, user=cls.visitor, member_role=MembershipRole.STUDENT)
        cls.project = Project.objects.create(
            author=cls.owner, study_class=classroom, subject=Subject.objects.get(name="Информатика"),
            title="Учебный проект", topic="Тема", description="Описание", file_key="sample-key",
            file_name="работа.docx", file_format="docx", file_size=4,
        )

    def signed_in(self, user):
        client = Client()
        _, token = issue_session(user=user, ip="127.0.0.1")
        client.cookies[settings.SESSION_COOKIE_NAME] = token
        return client

    def setUp(self):
        self.detail = reverse("project_detail", args=[self.project.pk])
        self.download = reverse("project_download", args=[self.project.pk])

    @patch("web.project_views.storage_from_environment")
    def test_owner_downloads_exact_bytes_and_closes_storage(self, factory):
        body = BytesIO(b"test")

        @contextmanager
        def object_stream(key):
            self.assertEqual(key, self.project.file_key)
            with body:
                yield body

        factory.return_value.get.side_effect = object_stream
        owner = self.signed_in(self.owner)
        self.assertContains(owner.get(self.detail), "Ожидает модерации")
        response = owner.get(self.download)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.streaming)
        self.assertIn("attachment", response["Content-Disposition"])
        self.assertEqual(response["Content-Length"], "4")
        self.assertEqual(b"".join(response.streaming_content), b"test")
        self.assertTrue(body.closed)

    @patch("web.project_views.storage_from_environment")
    def test_guest_other_users_and_archived_projects_cannot_download(self, factory):
        other_student = self.signed_in(self.visitor)
        outside_teacher = self.signed_in(self.other_teacher)
        outside_moderator = self.signed_in(self.other_moderator)
        for url in (self.detail, self.download):
            self.assertRedirects(self.client.get(url), reverse("sign_in"))
            self.assertEqual(other_student.get(url).status_code, 403)
            self.assertEqual(outside_teacher.get(url).status_code, 403)
            self.assertEqual(outside_moderator.get(url).status_code, 403)
        self.assertEqual(self.signed_in(self.teacher).get(self.detail).status_code, 200)
        self.assertEqual(self.signed_in(self.moderator).get(self.detail).status_code, 200)

        Project.objects.filter(pk=self.project.pk).update(status=ProjectStatus.APPROVED)
        self.assertContains(other_student.get(self.detail), "Одобрен")
        Project.objects.filter(pk=self.project.pk).update(archived_at=timezone.now())
        self.assertEqual(other_student.get(self.detail).status_code, 404)
        self.assertEqual(other_student.get(self.download).status_code, 404)
        factory.assert_not_called()

    @patch("web.project_views.storage_from_environment")
    def test_partial_download_closes_without_reading_rest(self, factory):
        body = BytesIO(b"a" * (3 * 64 * 1024))

        @contextmanager
        def object_stream(key):
            with body:
                yield body

        factory.return_value.get.side_effect = object_stream
        Project.objects.filter(pk=self.project.pk).update(file_size=3 * 64 * 1024)
        response = self.signed_in(self.owner).get(self.download)
        try:
            self.assertEqual(body.tell(), 0)
            reader = iter(response.streaming_content)
            self.assertEqual(next(reader), b"a" * (64 * 1024))
            self.assertEqual(body.tell(), 64 * 1024)
        finally:
            response.close()
        self.assertTrue(body.closed)

    def test_edit_permission_and_storage_outage(self):
        self.assertTrue(can_edit_project(self.owner.pk, self.project))
        self.project.status = ProjectStatus.WITHDRAWN
        self.assertFalse(can_edit_project(self.owner.pk, self.project))
        self.assertTrue(can_edit_project(self.moderator.pk, self.project))
        self.project.archived_at = timezone.now()
        self.assertFalse(can_edit_project(self.moderator.pk, self.project))
        with patch("web.project_views.storage_from_environment", side_effect=StorageUnavailable):
            response = self.signed_in(self.owner).get(self.download)
        self.assertContains(response, "Файл временно недоступен", status_code=503)
        with patch("web.project_views.storage_from_environment") as factory:
            factory.return_value.get.side_effect = ObjectNotFound
            self.assertEqual(self.signed_in(self.owner).get(self.download).status_code, 404)
