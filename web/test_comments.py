from unittest.mock import patch

from django.conf import settings
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from modules.access.models import Department, DepartmentLevel, Role
from modules.access.repository import assign_role
from modules.accounts.models import UserAccount
from modules.accounts.repository import issue_session
from modules.moderation.test_storage import create_grade_fixture
from modules.notifications.models import EmailOutbox, Notification
from modules.projects.models import Comment, Project, ProjectStatus
from modules.projects.repository import find_active_project


class ProjectCommentsTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.author, classroom, cls.project = create_grade_fixture()
        cls.author.email = "author@example.test"
        cls.author.save(update_fields=["email"])
        cls.reader = UserAccount.objects.create(pd_consent_at=timezone.now(), status="active")
        cls.moderator = UserAccount.objects.create(pd_consent_at=timezone.now(), status="active")
        assign_role(user=cls.moderator, role=Role.MODERATOR, department=classroom.department)
        outside = Department.objects.create(name="Другой факультет", level=DepartmentLevel.FACULTY,
                                            parent=classroom.department)
        cls.outside_moderator = UserAccount.objects.create(pd_consent_at=timezone.now(), status="active")
        assign_role(user=cls.outside_moderator, role=Role.MODERATOR, department=outside)

    def signed_in(self, user):
        client = Client()
        _, token = issue_session(user=user, ip="127.0.0.1")
        client.cookies[settings.SESSION_COOKIE_NAME] = token
        return client

    def setUp(self):
        self.add_url = reverse("add_project_comment", args=[self.project.pk])

    def test_fragment_contains_comment_and_notifies_author(self):
        Project.objects.filter(pk=self.project.pk).update(status=ProjectStatus.APPROVED)
        reader = self.signed_in(self.reader)
        response = reader.post(self.add_url, {"body": "Вопрос о проекте"}, HTTP_ACCEPT="application/json")
        self.assertEqual(response.status_code, 201)
        self.assertIn("Вопрос о проекте", response.json()["html"])
        self.assertTrue(Notification.objects.filter(recipient=self.author, project=self.project, type="comment").exists())
        self.assertTrue(EmailOutbox.objects.filter(notification__project=self.project, to_address=self.author.email).exists())
        self.assertContains(reader.get(reverse("project_detail", args=[self.project.pk])), "Вопрос о проекте")

    def test_publication_length_and_moderator_actions(self):
        reader = self.signed_in(self.reader)
        self.assertEqual(reader.post(self.add_url, {"body": "Текст"}).status_code, 403)
        Project.objects.filter(pk=self.project.pk).update(status=ProjectStatus.APPROVED)
        for invalid in ("   ", "а" * 2001):
            self.assertEqual(reader.post(self.add_url, {"body": invalid}, HTTP_ACCEPT="application/json").status_code, 400)
        reader.post(self.add_url, {"body": "Общий комментарий"})
        comment = Comment.objects.get()
        private = Comment.objects.create(project=self.project, author=self.moderator, body="Закрытый отзыв",
                                         is_grade_feedback=True)
        delete = reverse("delete_project_comment", args=[self.project.pk, comment.pk])
        self.assertEqual(reader.post(delete).status_code, 403)
        self.assertEqual(self.signed_in(self.outside_moderator).post(delete).status_code, 403)
        self.assertNotContains(reader.get(reverse("project_detail", args=[self.project.pk])), "Закрытый отзыв")
        moderator = self.signed_in(self.moderator)
        self.assertEqual(moderator.post(delete).status_code, 302)
        self.assertFalse(Comment.objects.filter(pk=comment.pk).exists())
        self.assertEqual(moderator.post(reverse("delete_project_comment", args=[self.project.pk, private.pk])).status_code, 404)
        self.assertTrue(Comment.objects.filter(pk=private.pk).exists())

    def test_fragment_does_not_reread_project_after_publication(self):
        Project.objects.filter(pk=self.project.pk).update(status=ProjectStatus.APPROVED)
        with patch("modules.projects.repository.find_active_project", wraps=find_active_project) as read:
            response = self.signed_in(self.reader).post(
                self.add_url, {"body": "Вопрос о проекте"}, HTTP_ACCEPT="application/json",
            )
        self.assertTrue(read.call_args_list)
        self.assertTrue(all(call.kwargs.get("lock") for call in read.call_args_list))
        self.assertEqual(response.status_code, 201)
        Project.objects.filter(pk=self.project.pk).update(archived_at=timezone.now())
        self.assertEqual(self.signed_in(self.reader).post(self.add_url, {"body": "Текст"}).status_code, 404)
