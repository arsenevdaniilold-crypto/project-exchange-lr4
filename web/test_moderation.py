from uuid import uuid4

from django.conf import settings
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from modules.access.models import Department, DepartmentLevel, Role
from modules.access.repository import assign_role
from modules.accounts.models import UserAccount
from modules.accounts.repository import issue_session
from modules.audit.models import AuditLog
from modules.classes.models import ClassMember, MembershipRole, StudyClass
from modules.notifications.models import Notification
from modules.projects.models import Project, ProjectStatus, Subject
from modules.projects.repository import published_projects


class ModerationPageTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        root = Department.objects.get(level=DepartmentLevel.UNIVERSITY)
        faculty = Department.objects.create(name="Факультет", level=DepartmentLevel.FACULTY, parent=root)
        outside = Department.objects.create(name="Другой факультет", level=DepartmentLevel.FACULTY, parent=root)
        chair = Department.objects.create(name="Кафедра", level=DepartmentLevel.CHAIR, parent=faculty)
        people = {
            role: UserAccount.objects.create(email=f"{role}@example.test", pd_consent_at=timezone.now(), status="active")
            for role in ("student", "teacher", "reviewer", "second", "outsider")
        }
        cls.student, cls.teacher, cls.reviewer, cls.second, cls.outsider = people.values()
        assign_role(user=cls.teacher, role=Role.TEACHER, department=chair)
        assign_role(user=cls.reviewer, role=Role.MODERATOR, department=faculty)
        assign_role(user=cls.second, role=Role.MODERATOR, department=chair)
        assign_role(user=cls.outsider, role=Role.MODERATOR, department=outside)
        classroom = StudyClass.objects.create(name="Класс А", department=chair, created_by=cls.teacher)
        ClassMember.objects.create(study_class=classroom, user=cls.teacher, member_role=MembershipRole.TEACHER)
        for title, archived in (("Учебный проект", False), ("Архивный проект", True)):
            project = Project.objects.create(
                title=title, author=cls.student, study_class=classroom, subject=Subject.objects.get(name="Информатика"),
                topic="Тема", description="Описание", file_key=uuid4().hex, file_name="test.docx", file_format="docx",
                file_size=4, archived_at=timezone.now() if archived else None,
            )
            if not archived:
                cls.project = project

    def signed_in(self, user):
        client = Client()
        _, token = issue_session(user=user, ip="127.0.0.1")
        client.cookies[settings.SESSION_COOKIE_NAME] = token
        return client

    def setUp(self):
        self.item = reverse("moderation_review", args=[self.project.pk])

    def test_queue_excludes_archive_and_outside_scope(self):
        queue = reverse("moderation_queue")
        scoped = self.signed_in(self.reviewer).get(queue)
        self.assertContains(scoped, "Учебный проект")
        self.assertNotContains(scoped, "Архивный проект")
        outside = self.signed_in(self.outsider)
        self.assertNotContains(outside.get(queue), "Учебный проект")
        self.assertEqual(outside.post(self.item, {"decision": "approved"}).status_code, 403)
        self.assertEqual(self.signed_in(self.student).get(queue).status_code, 403)

    def test_approval_publishes_and_notifies_author_and_teacher_once(self):
        approved = self.signed_in(self.reviewer).post(self.item, {"decision": "approved"})
        self.assertRedirects(approved, reverse("project_detail", args=[self.project.pk]))
        self.assertTrue(published_projects().filter(pk=self.project.pk).exists())
        self.assertSetEqual(
            set(Notification.objects.filter(project=self.project).values_list("recipient_id", flat=True)),
            {self.student.pk, self.teacher.pk},
        )
        repeated = self.signed_in(self.second).post(self.item, {"decision": "rejected", "reason": "Причина"})
        self.assertContains(repeated, "Проект уже обработан", status_code=409)
        self.assertEqual(AuditLog.objects.filter(entity_type="project", entity_id=self.project.pk).count(), 1)

    def test_rejection_requires_reason_and_keeps_it_for_author(self):
        reviewer = self.signed_in(self.reviewer)
        self.assertContains(reviewer.post(self.item, {"decision": "rejected"}), "Укажите причину.", status_code=400)
        self.project.refresh_from_db()
        self.assertEqual(self.project.status, ProjectStatus.PENDING)
        self.assertEqual(reviewer.post(self.item, {"decision": "rejected", "reason": "Уточните описание."}).status_code, 302)
        self.project.refresh_from_db()
        self.assertEqual(self.project.status, ProjectStatus.REJECTED)
        author_page = self.signed_in(self.student).get(reverse("project_detail", args=[self.project.pk]))
        self.assertContains(author_page, "Уточните описание.")
        self.assertEqual(Notification.objects.filter(project=self.project).count(), 1)
