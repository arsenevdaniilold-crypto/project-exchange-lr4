from django.conf import settings
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from modules.access.models import Role
from modules.access.repository import assign_role
from modules.accounts.models import UserAccount
from modules.accounts.repository import issue_session
from modules.audit.models import AuditLog
from modules.moderation.test_storage import create_grade_fixture
from modules.projects.models import Comment, Project, ProjectStatus


class ProjectArchiveTest(TestCase):
    def sign_in(self, user):
        _, token = issue_session(user=user, ip="127.0.0.1")
        self.client.cookies[settings.SESSION_COOKIE_NAME] = token

    def test_owner_can_cancel_pending_only_before_feedback(self):
        owner, _, project = create_grade_fixture()
        self.sign_in(owner)
        url = reverse("project_cancel", args=[project.pk])
        Comment.objects.create(project=project, author=owner, body="Существующий отзыв")
        self.assertEqual(self.client.post(url).status_code, 403)
        Comment.objects.filter(project=project).delete()
        Project.objects.filter(pk=project.pk).update(status=ProjectStatus.APPROVED)
        self.assertEqual(self.client.post(url).status_code, 403)
        Project.objects.filter(pk=project.pk).update(status=ProjectStatus.PENDING)
        self.assertRedirects(self.client.post(url), reverse("cabinet"))
        self.assertNotContains(self.client.get(reverse("cabinet")), reverse("project_detail", args=[project.pk]))
        project.refresh_from_db()
        self.assertIsNotNone(project.archived_at)
        self.assertEqual(project.status, ProjectStatus.PENDING)

    def test_moderator_can_archive_approved_audit_and_hide_download(self):
        owner, classroom, project = create_grade_fixture()
        moderator = UserAccount.objects.create(status="active", pd_consent_at=timezone.now())
        assign_role(user=moderator, role=Role.MODERATOR, department=classroom.department)
        Project.objects.filter(pk=project.pk).update(status=ProjectStatus.APPROVED)
        url = reverse("project_archive", args=[project.pk])
        self.sign_in(owner)
        self.assertEqual(self.client.post(url, {"reason": "rule_violation"}).status_code, 403)
        self.sign_in(moderator)
        self.assertEqual(self.client.post(url, {"reason": "fake"}).status_code, 400)
        self.assertEqual(self.client.post(url, {"reason": "rule_violation"}).status_code, 302)
        project.refresh_from_db()
        self.assertEqual(project.status, ProjectStatus.APPROVED)
        self.assertIsNotNone(project.archived_at)
        audit = AuditLog.objects.get(entity_type="project", entity_id=project.pk, action="delete")
        self.assertEqual((audit.user_id, audit.reason), (moderator.pk, "rule_violation"))
        self.assertEqual(self.client.get(reverse("project_download", args=[project.pk])).status_code, 404)
