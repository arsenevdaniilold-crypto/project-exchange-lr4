from django.conf import settings
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from modules.accounts.models import UserAccount
from modules.accounts.repository import issue_session
from modules.moderation.test_storage import create_grade_fixture
from modules.notifications.models import NotificationType
from modules.notifications.service import notify
from modules.projects.models import Project


class NotificationsTest(TestCase):
    def test_inbox_scope_count_marking_and_project_link(self):
        account, _, project = create_grade_fixture()
        account.email = "recipient@example.test"
        account.save(update_fields=["email"])
        other = UserAccount.objects.create(email="other@example.test", status="active", pd_consent_at=timezone.now())
        foreign = notify(recipient_id=other.pk, kind=NotificationType.ADMIN_ALERT, message="Чужое событие")
        _, token = issue_session(user=account, ip="127.0.0.1")
        self.client.cookies[settings.SESSION_COOKIE_NAME] = token
        url = reverse("notification_list")
        self.assertContains(self.client.get(reverse("home")), "Уведомления (0)")
        notice = notify(recipient_id=account.pk, kind=NotificationType.MODERATION, project_id=project.pk,
                        message="Мой проект")
        link = reverse("project_detail", args=[project.pk])
        response = self.client.get(url)
        self.assertContains(response, "Уведомления (1)")
        self.assertContains(response, link)
        self.assertNotContains(response, "Чужое событие")
        self.assertEqual(self.client.post(reverse("notification_read_one", args=[foreign.pk])).status_code, 403)
        mark = reverse("notification_read_one", args=[notice.pk])
        self.assertEqual(self.client.get(mark).status_code, 405)
        strict = Client(enforce_csrf_checks=True)
        strict.cookies[settings.SESSION_COOKIE_NAME] = token
        self.assertEqual(strict.post(mark).status_code, 403)
        self.assertRedirects(self.client.post(mark), url)
        notice.refresh_from_db()
        self.assertTrue(notice.is_read)
        for _ in range(21):
            notify(recipient_id=account.pk, kind=NotificationType.ADMIN_ALERT)
        self.assertEqual(len(self.client.get(url).context["page"]), 20)
        self.assertRedirects(self.client.post(reverse("notification_read_all")), url)
        self.assertContains(self.client.get(url), "Уведомления (0)")
        foreign.refresh_from_db()
        self.assertFalse(foreign.is_read)
        Project.objects.filter(pk=project.pk).update(archived_at=timezone.now())
        self.assertNotContains(self.client.get(url, {"page": 2}), link)
        _, _, hidden = create_grade_fixture()
        notify(recipient_id=account.pk, kind=NotificationType.MODERATION, project_id=hidden.pk)
        self.assertNotContains(self.client.get(url), reverse("project_detail", args=[hidden.pk]))
