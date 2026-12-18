import os
from unittest import skipUnless

from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from integrations.storage import ObjectNotFound, storage_from_environment
from modules.access.models import Role
from modules.access.repository import assign_role
from modules.accounts.models import UserAccount
from modules.accounts.repository import issue_session
from modules.classes.models import ClassMaterial, ClassMember
from modules.moderation.test_storage import create_grade_fixture


class MaterialTest(TestCase):
    def setUp(self):
        teacher, self.classroom, _ = create_grade_fixture()
        student = UserAccount.objects.create(status="active", pd_consent_at=timezone.now())
        outsider = UserAccount.objects.create(status="active", pd_consent_at=timezone.now())
        assign_role(user=teacher, role=Role.TEACHER)
        ClassMember.objects.create(study_class=self.classroom, user=teacher, member_role="teacher")
        ClassMember.objects.create(study_class=self.classroom, user=student, member_role="student")
        self.teacher, self.student, self.outside = [self.login_as(user) for user in (teacher, student, outsider)]
        self.upload = reverse("material_upload", args=[self.classroom.pk])

    def login_as(self, user):
        client = Client()
        _, token = issue_session(user=user, ip="127.0.0.1")
        client.cookies[settings.SESSION_COOKIE_NAME] = token
        return client

    def test_invalid_uploads(self):
        self.assertEqual(self.student.post(self.upload).status_code, 403)
        for name, body in (("bad.pdf", b"pdf"), ("big.docx", bytes(15 * 1024 * 1024 + 1))):
            fields = {"title": "Материал", "attachment": SimpleUploadedFile(name, body)}
            self.assertEqual(self.teacher.post(self.upload, fields).status_code, 400)
        self.assertFalse(ClassMaterial.objects.exists())

    @skipUnless(os.environ.get("TEST_LOCAL_S3") == "1", "Нет локального S3")
    def test_class_document_round_trip(self):
        data = (settings.BASE_DIR / "common" / "fixtures" / "sample.docx").read_bytes()
        fields = {"title": "Задание", "attachment": SimpleUploadedFile("work.docx", data)}
        self.assertEqual(self.teacher.post(self.upload, fields).status_code, 302)
        item = ClassMaterial.objects.get()
        storage = storage_from_environment()
        self.addCleanup(storage.delete, item.file_key)
        args = [self.classroom.pk, item.pk]
        download = reverse("material_download", args=args)
        remove = reverse("material_remove", args=args)
        self.assertEqual(self.outside.get(download).status_code, 403)
        self.assertEqual(self.student.post(remove).status_code, 403)
        self.assertContains(self.student.get(reverse("class_detail", args=[self.classroom.pk])), "Задание")
        self.assertEqual(b"".join(self.student.get(download).streaming_content), data)
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.teacher.post(remove).status_code, 302)
        self.assertEqual(self.student.get(download).status_code, 404)
        with self.assertRaises(ObjectNotFound), storage.get(item.file_key):
            pass
