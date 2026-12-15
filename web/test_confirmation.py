import os
from datetime import timedelta
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from cryptography.fernet import Fernet
from django.conf import settings
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from modules.accounts.models import AccountStatus, EmailToken
from modules.accounts.repository import create_account, issue_email_token
from modules.audit.models import AuditLog
from modules.notifications.mail_content import open_for_delivery
from modules.notifications.models import EmailOutbox


class ConfirmationTest(TestCase):
    def setUp(self):
        self.account = create_account(email="confirm@example.test", full_name="Студент",
                                      password="LocalPass123", pd_consent_at=timezone.now())
        self.record, self.raw = issue_email_token(user=self.account, purpose=EmailToken.Purpose.CONFIRM,
                                                  expires_at=timezone.now() + timedelta(hours=24))
        self.confirm = reverse("confirm_registration")
        self.resend = reverse("resend_confirmation")
        patcher = patch.dict(os.environ, {"LR4_MAIL_KEY": Fernet.generate_key().decode("ascii"),
                                        "LR4_PUBLIC_ORIGIN": "http://127.0.0.1:8000"})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_visit_and_csrf_then_confirm_once_and_sign_in(self):
        self.assertContains(self.client.get(self.confirm), "Подтвердить почту")
        self.account.refresh_from_db()
        self.assertEqual(self.account.status, AccountStatus.PENDING)
        strict = Client(enforce_csrf_checks=True)
        self.assertEqual(strict.post(self.confirm, {"token": self.raw}).status_code, 403)
        self.assertContains(self.client.post(self.confirm, {"token": self.raw}), "Почта подтверждена")
        self.account.refresh_from_db()
        self.record.refresh_from_db()
        self.assertEqual(self.account.status, AccountStatus.ACTIVE)
        self.assertIsNotNone(self.record.used_at)
        self.assertTrue(AuditLog.objects.filter(entity_type="account", entity_id=self.account.pk, action="update").exists())
        reused = self.client.post(self.confirm, {"token": self.raw})
        self.assertContains(reused, "Отправить письмо ещё раз", status_code=400)
        self.assertNotContains(reused, self.raw, status_code=400)
        login = self.client.post(reverse("sign_in"), {"email": self.account.email, "password": "LocalPass123"})
        self.assertRedirects(login, reverse("cabinet"))
        self.assertIn(settings.SESSION_COOKIE_NAME, login.cookies)

    def test_expired_link_resend_invalidation_and_new_link(self):
        EmailToken.objects.filter(pk=self.record.pk).update(expires_at=timezone.now())
        self.assertContains(self.client.post(self.confirm, {"token": self.raw}), "Ссылка истекла", status_code=400)
        self.assertEqual(self.client.post(self.resend, {"email": self.account.email}).status_code, 202)
        self.record.refresh_from_db()
        self.assertIsNotNone(self.record.used_at)
        entry = EmailOutbox.objects.get(to_address=self.account.email)
        link = open_for_delivery(entry).text.splitlines()[-1]
        new_raw = parse_qs(urlsplit(link).fragment)["token"][0]
        self.assertNotEqual(new_raw, self.raw)
        self.assertContains(self.client.post(self.confirm, {"token": new_raw}), "Почта подтверждена")

    def test_resend_rolls_back_old_token_invalidation_when_queue_fails(self):
        with patch("web.registration_views.queue_confirmation", side_effect=ValueError("test queue failure")):
            self.assertEqual(self.client.post(self.resend, {"email": self.account.email}).status_code, 503)
        self.record.refresh_from_db()
        self.assertIsNone(self.record.used_at)
        self.assertEqual(EmailToken.objects.count(), 1)

    def test_resend_makes_a_live_link_unusable(self):
        self.assertEqual(self.client.post(self.resend, {"email": self.account.email}).status_code, 202)
        self.assertEqual(self.client.post(self.confirm, {"token": self.raw}).status_code, 400)
        link = open_for_delivery(EmailOutbox.objects.get()).text.splitlines()[-1]
        new_raw = parse_qs(urlsplit(link).fragment)["token"][0]
        self.assertContains(self.client.post(self.confirm, {"token": new_raw}), "Почта подтверждена")

    def test_activation_rolls_back_if_audit_fails(self):
        with patch("web.registration_views.record", side_effect=RuntimeError("test audit failure")):
            with self.assertRaises(RuntimeError):
                self.client.post(self.confirm, {"token": self.raw})
        self.account.refresh_from_db()
        self.record.refresh_from_db()
        self.assertEqual(self.account.status, AccountStatus.PENDING)
        self.assertIsNone(self.record.used_at)

    def test_resend_for_unknown_address_keeps_same_reply(self):
        result = self.client.post(self.resend, {"email": "unknown@example.test"})
        self.assertContains(result, "Если этот адрес ожидает подтверждения", status_code=202)
        self.assertFalse(EmailOutbox.objects.exists())
