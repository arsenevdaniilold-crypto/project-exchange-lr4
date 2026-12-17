from datetime import timedelta
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from cryptography.fernet import Fernet
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from modules.accounts.models import AccountStatus, EmailToken, UserSession
from modules.accounts.repository import create_account, issue_email_token
from modules.audit.models import AuditLog
from modules.moderation.models import SystemSetting
from modules.notifications.mail_content import open_for_delivery
from modules.notifications.models import EmailOutbox


class PasswordResetTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.account = create_account(email="reset@example.test", password="Previous123", full_name="Студент",
                                     pd_consent_at=timezone.now(), status=AccountStatus.ACTIVE)

    def setUp(self):
        self.request_link = reverse("password_reset_request")
        self.change_password = reverse("password_reset_complete")
        self.sign_in = reverse("sign_in")
        patcher = patch.dict("os.environ", {"LR4_MAIL_KEY": Fernet.generate_key().decode("ascii"),
                                           "LR4_PUBLIC_ORIGIN": "http://127.0.0.1:8000"})
        patcher.start()
        self.addCleanup(patcher.stop)

    def login(self, client, password):
        return client.post(self.sign_in, {"email": self.account.email, "password": password})

    def test_password_reset_through_queued_link_closes_all_sessions(self):
        first, second = Client(), Client()
        for client in (first, second):
            self.assertRedirects(self.login(client, "Previous123"), reverse("cabinet"))
        start = timezone.now()
        self.assertEqual(self.client.post(self.request_link, {"email": self.account.email}).status_code, 202)
        outbox = EmailOutbox.objects.get(to_address=self.account.email)
        self.assertTrue(outbox.is_encrypted)
        url = urlsplit(open_for_delivery(outbox).text.splitlines()[-1])
        self.assertEqual(url.path, self.change_password)
        token = parse_qs(url.fragment)["token"][0]
        issued = EmailToken.objects.get(user=self.account, purpose=EmailToken.Purpose.RESET)
        self.assertGreaterEqual(issued.expires_at, start + timedelta(hours=24))
        invalid = self.client.post(self.change_password, {"token": token, "password": "abcdefgh"})
        self.assertContains(invalid, "включая букву и цифру", status_code=400)
        retry_token = invalid.context["form"]["token"]
        self.assertTrue(retry_token.is_hidden)
        self.assertEqual(retry_token.value(), token)
        issued.refresh_from_db()
        self.assertIsNone(issued.used_at)
        strict = Client(enforce_csrf_checks=True)
        self.assertEqual(strict.post(self.change_password, {"token": token, "password": "Replacement123"}).status_code, 403)
        fields = {"token": retry_token.value(), "password": "Replacement123"}
        self.assertContains(self.client.post(self.change_password, fields), "Пароль обновлён")
        self.assertContains(self.client.post(self.change_password, fields), "Ссылка истекла", status_code=400)
        self.assertFalse(UserSession.objects.filter(user=self.account, ended_at__isnull=True).exists())
        for client in (first, second):
            self.assertRedirects(client.get(reverse("cabinet")), self.sign_in)
        self.assertContains(self.login(self.client, "Previous123"), "Неверный логин или пароль")
        self.assertRedirects(self.login(self.client, "Replacement123"), reverse("cabinet"))
        self.assertTrue(AuditLog.objects.filter(entity_type="account", entity_id=self.account.pk,
                                               reason="password_reset").exists())

    def test_same_reply_for_unknown_address_and_only_live_reset_token_accepted(self):
        SystemSetting.objects.filter(pk="email_token_hours").update(value="2")
        now = timezone.now()
        unknown = self.client.post(self.request_link, {"email": "unknown@example.test"})
        self.assertFalse(EmailOutbox.objects.exists())
        known = self.client.post(self.request_link, {"email": self.account.email})
        self.assertEqual((unknown.status_code, unknown.content), (known.status_code, known.content))
        self.assertGreaterEqual(EmailToken.objects.get().expires_at, now + timedelta(hours=2))
        for purpose, expires_at in ((EmailToken.Purpose.RESET, now), (EmailToken.Purpose.CONFIRM, now + timedelta(hours=2))):
            _, token = issue_email_token(user=self.account, purpose=purpose, expires_at=expires_at)
            self.assertContains(self.client.post(self.change_password, {"token": token, "password": "Replacement123"}),
                                "Ссылка истекла", status_code=400)
