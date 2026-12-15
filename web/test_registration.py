import os
from unittest import skipUnless
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

from cryptography.fernet import Fernet
from django.contrib.auth.hashers import check_password
from django.db import IntegrityError
from django.test import TestCase
from django.urls import reverse

from integrations.directory.ldap import DirectoryResult, DirectoryUser
from modules.access.models import Department, DepartmentLevel, StudyGroup
from modules.accounts.models import EmailToken, UserAccount
from modules.accounts.repository import token_digest
from modules.audit.models import AuditLog
from modules.notifications.mail_content import open_for_delivery
from modules.notifications.models import EmailOutbox


class DirectoryRegistrationTest(TestCase):
    def setUp(self):
        root = Department.objects.get(level=DepartmentLevel.UNIVERSITY)
        department = Department.objects.create(name="Test Department", level=DepartmentLevel.FACULTY, parent=root)
        self.group = StudyGroup.objects.create(name="Группа 38", ad_dn="cn=gr38,dc=lr4,dc=test", department=department)
        self.identity = DirectoryUser(uuid4(), "student01@lr4.test", "Студент", department.name, (self.group.ad_dn,))
        self.fields = {"full_name": "Студент", "email": self.identity.email, "password": "abcd1234", "consent": "on"}
        patcher = patch.dict(os.environ, {"LR4_MAIL_KEY": Fernet.generate_key().decode("ascii"),
                                        "LR4_PUBLIC_ORIGIN": "http://127.0.0.1:8000"})
        patcher.start()
        self.addCleanup(patcher.stop)

    def post_with_directory(self, result):
        with patch("web.registration_views.directory_from_environment") as directory:
            directory.return_value.find_user.return_value = result
            return self.client.post(reverse("register"), self.fields)

    def check_saved_registration(self, result):
        self.assertContains(result, "Письмо со ссылкой поставлено в очередь", status_code=201)
        account = UserAccount.objects.get(email=self.identity.email)
        self.assertEqual((account.status, account.group_id), ("pending", self.group.pk))
        self.assertTrue(check_password(self.fields["password"], account.password_hash))
        item = EmailOutbox.objects.get(to_address=account.email)
        link = open_for_delivery(item).text.splitlines()[-1]
        raw = parse_qs(urlsplit(link).fragment)["token"][0]
        self.assertNotIn(raw, item.body + item.html_body)
        token = EmailToken.objects.get(user=account)
        self.assertEqual(token.token_hash, token_digest(raw))
        self.assertEqual(AuditLog.objects.get(entity_type="account").new_value["status"], "pending")
        return account

    def test_saves_account_and_encrypted_letter(self):
        account = self.check_saved_registration(self.post_with_directory(DirectoryResult(value=self.identity)))
        self.assertEqual(account.ad_guid, self.identity.guid)

    def test_unavailable_missing_and_failed_queue_never_create_account(self):
        self.assertEqual(self.post_with_directory(DirectoryResult(unavailable=True)).status_code, 503)
        self.assertEqual(self.post_with_directory(DirectoryResult()).status_code, 400)
        with patch("web.registration_views.queue_email", side_effect=ValueError("test queue failure")):
            self.assertEqual(self.post_with_directory(DirectoryResult(value=self.identity)).status_code, 503)
        with patch("web.registration_views.queue_email", side_effect=IntegrityError("test queue constraint")):
            self.assertEqual(self.post_with_directory(DirectoryResult(value=self.identity)).status_code, 503)
        self.assertFalse(UserAccount.objects.exists())
        self.assertFalse(EmailToken.objects.exists())
        self.assertFalse(AuditLog.objects.exists())
        self.assertFalse(EmailOutbox.objects.exists())

    def test_existing_directory_guid_rejects_second_address(self):
        self.check_saved_registration(self.post_with_directory(DirectoryResult(value=self.identity)))
        self.fields["email"] = "new-address@lr4.test"
        result = self.post_with_directory(DirectoryResult(value=self.identity))
        self.assertContains(result, "уже есть учётная запись", status_code=409)
        self.assertEqual(UserAccount.objects.count(), 1)

    @skipUnless(os.environ.get("TEST_LOCAL_LDAP") == "1", "Нет локального каталога LDAP")
    def test_registers_from_real_local_directory(self):
        self.check_saved_registration(self.client.post(reverse("register"), self.fields))
