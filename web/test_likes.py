from django.conf import settings
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from modules.accounts.models import UserAccount
from modules.accounts.repository import issue_session
from modules.moderation.test_storage import create_grade_fixture
from modules.notifications.models import Notification
from modules.projects.models import Project, ProjectLike, ProjectStatus


class ProjectLikeTest(TestCase):
    def test_only_readers_can_mark_a_published_project_once(self):
        author, _, project = create_grade_fixture()
        author.email = "author@example.test"
        author.save(update_fields=["email"])
        reader = UserAccount.objects.create(status="active", pd_consent_at=timezone.now())
        url = reverse("project_like", args=[project.pk])
        detail = reverse("project_detail", args=[project.pk])
        _, token = issue_session(user=reader, ip="127.0.0.1")
        self.client.cookies[settings.SESSION_COOKIE_NAME] = token
        self.assertEqual(self.client.post(url, {"action": "like"}).status_code, 403)
        Project.objects.filter(pk=project.pk).update(status=ProjectStatus.APPROVED)
        for _ in range(2):
            self.assertRedirects(self.client.post(url, {"action": "like"}), detail)
        self.assertEqual(ProjectLike.objects.filter(project=project).count(), 1)
        self.assertEqual(Notification.objects.filter(project=project, recipient=author, type="like").count(), 1)
        self.assertContains(self.client.get(detail), "Отметки «Нравится» — 1")
        self.assertRedirects(self.client.post(url, {"action": "unlike"}), detail)
        self.assertFalse(ProjectLike.objects.filter(project=project).exists())
        self.assertContains(self.client.get(detail), "Отметки «Нравится» — 0")
        _, token = issue_session(user=author, ip="127.0.0.1")
        self.client.cookies[settings.SESSION_COOKIE_NAME] = token
        self.assertEqual(self.client.post(url, {"action": "like"}).status_code, 403)
        Project.objects.filter(pk=project.pk).update(archived_at=timezone.now())
        self.assertEqual(self.client.post(url, {"action": "like"}).status_code, 404)
