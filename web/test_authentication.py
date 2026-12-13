"""Сценарии приёмки входа TASK-020 на PostgreSQL."""

from secrets import token_urlsafe
from sys import exc_info
from unittest.mock import patch

from django.conf import settings
from django.test import Client, RequestFactory, TestCase
from django.urls import reverse
from django.utils import timezone
from django.views.debug import ExceptionReporter, SafeExceptionReporterFilter
from django.views.decorators.debug import sensitive_variables

from modules.accounts import authentication, repository
from modules.accounts.models import AccountStatus, LoginLog, UserSession
from web import auth_views


class SignInTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.account = repository.create_account(
            email="student@example.test",
            password="local-test-password",
            full_name="Тестовый студент",
            pd_consent_at=timezone.now(),
        )
        cls.account.status = AccountStatus.ACTIVE
        cls.account.save(update_fields=["status"])

    def sign_in(self, email=None, password="local-test-password"):
        return self.client.post(
            reverse("sign_in"),
            {"email": email or self.account.email, "password": password},
            REMOTE_ADDR="127.0.0.1",
        )

    def test_valid_credentials_open_cabinet_and_log_attempt(self):
        response = self.sign_in(email="STUDENT@EXAMPLE.TEST")
        self.assertRedirects(response, reverse("cabinet"))
        self.assertContains(self.client.get(reverse("cabinet")), "Тестовый студент")
        cookie = response.cookies[settings.SESSION_COOKIE_NAME]
        self.assertTrue(cookie["secure"])
        self.assertTrue(cookie["httponly"])
        self.assertNotEqual(cookie.value, UserSession.objects.get().token_hash)
        entry = LoginLog.objects.get()
        self.assertEqual(entry.user_id, self.account.pk)
        self.assertEqual(entry.ip, "127.0.0.1")
        self.assertTrue(entry.success)

    def test_unknown_email_and_bad_password_have_the_same_message(self):
        first = self.sign_in(email="unknown@example.test")
        second = self.sign_in(password="incorrect")
        self.assertContains(first, authentication.INVALID_CREDENTIALS)
        self.assertContains(second, authentication.INVALID_CREDENTIALS)
        self.assertEqual(LoginLog.objects.filter(success=False).count(), 2)
        self.assertTrue(LoginLog.objects.filter(success=False, user__isnull=True).exists())
        self.assertFalse(UserSession.objects.exists())

    def test_inactive_accounts_cannot_sign_in(self):
        for status, message in authentication.INACTIVE_MESSAGES.items():
            with self.subTest(status=status):
                self.account.status = status
                self.account.save(update_fields=["status"])
                response = self.sign_in()
                self.assertContains(response, message)
                self.assertNotIn(settings.SESSION_COOKIE_NAME, response.cookies)
        self.assertFalse(UserSession.objects.exists())

    def test_signing_out_revokes_session(self):
        self.sign_in()
        cookie = self.client.cookies[settings.SESSION_COOKIE_NAME].value
        self.assertRedirects(self.client.post(reverse("sign_out")), reverse("sign_in"))
        self.client.cookies[settings.SESSION_COOKIE_NAME] = cookie
        self.assertRedirects(self.client.get(reverse("cabinet")), reverse("sign_in"))
        self.assertIsNotNone(UserSession.objects.get().ended_at)

    def test_csrf_required_for_sign_in_and_sign_out(self):
        strict_client = Client(enforce_csrf_checks=True)
        self.assertEqual(strict_client.post(reverse("sign_in"), {}).status_code, 403)
        self.assertEqual(strict_client.post(reverse("sign_out"), {}).status_code, 403)

    def test_error_reports_mask_credentials_and_session_cookie(self):
        request = RequestFactory().post(
            reverse("sign_in"), {"email": self.account.email, "password": "incorrect"},
        )
        request.META["REMOTE_ADDR"] = "127.0.0.1"
        request.COOKIES[settings.SESSION_COOKIE_NAME] = "test-cookie-value"
        auth_views.sign_in(request)
        filter_ = SafeExceptionReporterFilter()
        post = filter_.get_post_parameters(request)
        self.assertEqual(post["email"], filter_.cleansed_substitute)
        self.assertEqual(post["password"], filter_.cleansed_substitute)
        self.assertEqual(filter_.get_safe_cookies(request)[settings.SESSION_COOKIE_NAME], filter_.cleansed_substitute)

    def test_full_error_report_does_not_show_login_arguments(self):
        test_email, test_password = f"{token_urlsafe(12)}@example.test", token_urlsafe(24)
        request = RequestFactory().post(reverse("sign_in"), {"email": test_email, "password": test_password})
        request.META["REMOTE_ADDR"] = "127.0.0.1"

        @sensitive_variables()
        def capture_error_report():
            try:
                auth_views.sign_in(request)
            except RuntimeError:
                return ExceptionReporter(request, *exc_info()).get_traceback_html()
            self.fail("Ожидался искусственный сбой репозитория.")

        with patch.object(repository, "find_account", side_effect=RuntimeError("test database failure")):
            report = capture_error_report()
        self.assertNotIn(test_email, report)
        self.assertNotIn(test_password, report)
