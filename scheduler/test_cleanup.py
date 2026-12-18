from datetime import timedelta
from unittest.mock import Mock, patch

from django.test import TestCase
from django.utils import timezone

from integrations.storage.s3 import S3Storage
from modules.classes.models import ClassMaterial
from modules.moderation.test_storage import create_grade_fixture
from modules.notifications.models import EmailOutbox

from .cleanup import clean_storage


class CleanupTest(TestCase):
    def test_only_old_unreferenced_files_and_sent_mail_are_removed(self):
        owner, classroom, project = create_grade_fixture()
        ClassMaterial.objects.create(study_class=classroom, title="Лекция", file_key="lecture", uploaded_by=owner)
        now = timezone.now()
        old = now - timedelta(days=31)
        client = Mock()
        objects = [{"Key": key, "LastModified": old} for key in (project.file_key, "lecture", "orphan")]
        objects.append({"Key": "recent", "LastModified": now})
        client.get_paginator.return_value.paginate.return_value = [{"Contents": objects}]
        for state, sent in (("sent", old), ("sent", now), ("failed", None), ("queued", None)):
            EmailOutbox.objects.create(to_address="test@example.test", created_at=old, status=state, sent_at=sent)
        with patch("scheduler.cleanup.storage_from_environment", return_value=S3Storage(client, "test")):
            clean_storage()
        client.delete_object.assert_called_once_with(Bucket="test", Key="orphan")
        self.assertCountEqual(EmailOutbox.objects.values_list("status", flat=True), ["sent", "queued", "failed"])
