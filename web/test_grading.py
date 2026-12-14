from decimal import Decimal
from importlib import import_module
from types import SimpleNamespace
from unittest.mock import patch

from django.apps import apps
from django.conf import settings
from django.db import connection
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from modules.access.models import Role
from modules.access.repository import assign_role
from modules.accounts.models import UserAccount
from modules.accounts.repository import issue_session
from modules.audit.models import AuditLog
from modules.classes.models import ClassMember, MembershipRole
from modules.moderation.models import Grade
from modules.moderation.grading import visible_rating
from modules.moderation.repository import create_grade
from modules.moderation.test_storage import create_grade_fixture
from modules.notifications.models import Notification
from modules.projects.models import Comment, Project, ProjectStatus


class GradePageTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.author, classroom, cls.project = create_grade_fixture()
        cls.author.email = "student@example.test"
        cls.author.save(update_fields=["email"])
        cls.teacher, cls.other_teacher, cls.visitor = (
            UserAccount.objects.create(pd_consent_at=timezone.now(), status="active") for _ in range(3)
        )
        for teacher in (cls.teacher, cls.other_teacher):
            assign_role(user=teacher, role=Role.TEACHER, department=classroom.department)
        ClassMember.objects.create(study_class=classroom, user=cls.teacher, member_role=MembershipRole.TEACHER)

    def signed_in(self, user):
        client = Client()
        _, token = issue_session(user=user, ip="127.0.0.1")
        client.cookies[settings.SESSION_COOKIE_NAME] = token
        return client

    def setUp(self):
        self.grade_url = reverse("project_grade", args=[self.project.pk])
        self.detail_url = reverse("project_detail", args=[self.project.pk])

    def test_teacher_posts_and_edits_private_feedback(self):
        Project.objects.filter(pk=self.project.pk).update(status=ProjectStatus.APPROVED)
        teacher = self.signed_in(self.teacher)
        self.assertContains(teacher.get(self.detail_url), "Сохранить оценку")
        response = teacher.post(self.grade_url, {"value": 4, "feedback": "Разверните выводы."})
        self.assertRedirects(response, self.detail_url)
        self.project.refresh_from_db()
        self.assertEqual(self.project.rating, Decimal("4.00"))
        author_page = self.signed_in(self.author).get(self.detail_url)
        self.assertContains(author_page, "4 из 5")
        self.assertContains(author_page, "Разверните выводы.")
        author_cabinet = self.signed_in(self.author).get(reverse("cabinet"))
        self.assertContains(author_cabinet, "4 из 5")
        self.assertContains(author_cabinet, "Разверните выводы.")
        visitor_page = self.signed_in(self.visitor).get(self.detail_url)
        self.assertNotContains(visitor_page, "4 из 5")
        self.assertNotContains(visitor_page, "Разверните выводы.")
        self.assertNotContains(visitor_page, "4,00")
        self.assertContains(visitor_page, "Недостаточно оценок для показа")
        self.assertContains(self.signed_in(self.other_teacher).get(self.detail_url), "Недостаточно оценок для показа")
        self.assertEqual(Notification.objects.filter(project=self.project, type="grade", recipient=self.author).count(), 1)

        teacher.post(self.grade_url, {"value": 5, "feedback": "Выводы уточнены."})
        self.project.refresh_from_db()
        self.assertEqual(self.project.rating, Decimal("5.00"))
        self.assertEqual(Grade.objects.filter(project=self.project).count(), 1)
        self.assertEqual(Comment.objects.filter(project=self.project).count(), 1)
        audit = AuditLog.objects.get(entity_type="grade", action="update")
        self.assertEqual((audit.old_value["value"], audit.new_value["value"]), (4, 5))

    def test_pending_archived_and_foreign_teacher_are_rejected(self):
        fields = {"value": 4, "feedback": "Отзыв"}
        teacher = self.signed_in(self.teacher)
        self.assertContains(teacher.post(self.grade_url, fields), "только одобренный проект", status_code=409)
        Project.objects.filter(pk=self.project.pk).update(status=ProjectStatus.APPROVED)
        self.assertEqual(self.signed_in(self.other_teacher).post(self.grade_url, fields).status_code, 403)
        Project.objects.filter(pk=self.project.pk).update(archived_at=timezone.now())
        self.assertContains(teacher.post(self.grade_url, fields), "Проект недоступен для оценки.", status_code=404)
        self.assertFalse(Grade.objects.exists())

    def test_rollback_covers_grade_feedback_rating_and_notification(self):
        Project.objects.filter(pk=self.project.pk).update(status=ProjectStatus.APPROVED)
        with patch("modules.moderation.grading.record", side_effect=RuntimeError("test grade audit failure")):
            with self.assertRaises(RuntimeError):
                self.signed_in(self.teacher).post(self.grade_url, {"value": 5, "feedback": "Отзыв"})
        self.project.refresh_from_db()
        self.assertIsNone(self.project.rating)
        self.assertFalse(Grade.objects.exists())
        self.assertFalse(Comment.objects.exists())
        self.assertFalse(Notification.objects.exists())

    def test_existing_teacher_feedback_is_marked_private(self):
        private = Comment.objects.create(project=self.project, author=self.teacher, body="Старый отзыв")
        public = Comment.objects.create(project=self.project, author=self.visitor, body="Обсуждение проекта")
        create_grade(project_id=self.project.pk, author_id=self.teacher.pk, value=4, kind="teacher", comment_id=private.pk)
        migration = import_module("modules.projects.migrations.0005_mark_existing_teacher_feedback")
        migration.mark_teacher_feedback(apps, SimpleNamespace(connection=connection))
        private.refresh_from_db()
        public.refresh_from_db()
        self.assertTrue(private.is_grade_feedback)
        self.assertFalse(public.is_grade_feedback)

    def test_public_rating_uses_same_snapshot_as_count(self):
        create_grade(project_id=self.project.pk, author_id=self.teacher.pk, value=4, kind="teacher")
        self.project.rating = Decimal("4.00")
        self.assertIsNone(visible_rating(self.visitor.pk, self.project))
        create_grade(project_id=self.project.pk, author_id=self.other_teacher.pk, value=5, kind="teacher")
        self.assertEqual(visible_rating(self.visitor.pk, self.project), Decimal("4.50"))
