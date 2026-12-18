from datetime import timedelta
from unittest.mock import patch

from django.test import TestCase
from django.utils import timezone

from modules.audit.models import AuditLog
from modules.moderation.models import Grade
from modules.moderation.test_storage import create_grade_fixture
from modules.notifications.models import Notification
from modules.projects.models import Comment, Project

from .retention import expire_data


class RetentionTest(TestCase):
    @patch("scheduler.retention.storage_from_environment")
    def test_only_archived_and_expired_projects_are_removed(self, storage):
        now = timezone.now()
        old = now - timedelta(days=1100)
        owner, _, expired = create_grade_fixture()
        _, _, recent = create_grade_fixture()
        _, _, active = create_grade_fixture()
        Project.objects.filter(pk=expired.pk).update(archived_at=old, status="approved")
        Project.objects.filter(pk=recent.pk).update(archived_at=now - timedelta(days=1060))
        Project.objects.filter(pk=active.pk).update(created_at=old, status="approved")
        comment = Comment.objects.create(project=expired, author=owner, body="Оценка")
        Grade.objects.create(project=expired, author=owner, kind="review", value=4, comment=comment)
        notice = Notification.objects.create(recipient=owner, project=expired, type="comment")
        for timestamp in (now, old):
            AuditLog.objects.create(user=owner, action="create", entity_type="project",
                                    entity_id=expired.pk, created_at=timestamp)
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(expire_data(), 1)
        storage.return_value.delete.assert_called_once_with(expired.file_key)
        self.assertFalse(Project.objects.filter(pk=expired.pk).exists())
        self.assertEqual(Project.objects.filter(pk__in=[active.pk, recent.pk]).count(), 2)
        self.assertEqual(AuditLog.objects.filter(entity_type="project", entity_id=expired.pk).count(), 1)
        notice.refresh_from_db()
        self.assertIsNone(notice.project_id)
        self.assertEqual(expire_data(), 0)
