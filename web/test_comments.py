from django.conf import settings
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from modules.access.models import Role
from modules.access.repository import assign_role
from modules.accounts.models import UserAccount
from modules.accounts.repository import issue_session
from modules.moderation.test_storage import create_grade_fixture
from modules.notifications.models import Notification
from modules.projects.models import Comment, Project, ProjectStatus


class ProjectCommentsTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.author, classroom, cls.project = create_grade_fixture()
        cls.author.email = "author@example.test"
        cls.author.save(update_fields=["email"])
        cls.reader = UserAccount.objects.create(pd_consent_at=timezone.now(), status="active")
        cls.moderator = UserAccount.objects.create(pd_consent_at=timezone.now(), status="active")
        assign_role(user=cls.moderator, role=Role.MODERATOR, department=classroom.department)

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
        moderator = self.signed_in(self.moderator)
        self.assertEqual(moderator.post(delete).status_code, 302)
        self.assertFalse(Comment.objects.filter(pk=comment.pk).exists())
        self.assertEqual(moderator.post(reverse("delete_project_comment", args=[self.project.pk, private.pk])).status_code, 404)
        self.assertTrue(Comment.objects.filter(pk=private.pk).exists())
