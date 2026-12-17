"""Приёмочные проверки хранения TASK-016."""

from datetime import timedelta
from uuid import uuid4

from django.contrib.auth.hashers import check_password
from django.db import IntegrityError, connection, transaction
from django.test import TestCase
from django.utils import timezone

from modules.accounts import repository
from modules.accounts.models import AccountStatus, EmailToken, UserAccount


class AccountRepositoryTests(TestCase):
    def setUp(self):
        self.account = repository.create_account(
            email="Student@example.test",
            password="local-test-password",
            full_name="Тестовый студент",
            pd_consent_at=timezone.now(),
            ad_guid=uuid4(),
        )

    def test_password_hash_and_case_insensitive_lookup(self):
        self.assertEqual(repository.find_account("STUDENT@example.test"), self.account)
        self.assertTrue(check_password("local-test-password", self.account.password_hash))
        self.assertTrue(self.account.password_hash.startswith("bcrypt_sha256$"))

    def test_database_rejects_duplicate_email_case_and_ad_guid(self):
        for values in (
            {"email": "STUDENT@EXAMPLE.TEST"},
            {"email": "another@example.test", "ad_guid": self.account.ad_guid},
        ):
            with self.subTest(values=values), self.assertRaises(IntegrityError), transaction.atomic():
                UserAccount.objects.create(pd_consent_at=timezone.now(), **values)

    def test_database_requires_consent_for_pending_and_active_accounts(self):
        for status in (AccountStatus.PENDING, AccountStatus.ACTIVE):
            with self.subTest(status=status), self.assertRaises(IntegrityError), transaction.atomic():
                UserAccount.objects.create(status=status, email="no-consent@example.test")

    def test_session_email_token_and_login_log_store_technical_data(self):
        session, session_token = repository.issue_session(user=self.account, ip="127.0.0.1")
        link, email_token = repository.issue_email_token(
            user=self.account, purpose=EmailToken.Purpose.CONFIRM,
            expires_at=timezone.now() + timedelta(days=1),
        )
        for record, clear_token in ((session, session_token), (link, email_token)):
            self.assertEqual(record.token_hash, repository.token_digest(clear_token))
            self.assertNotEqual(record.token_hash, clear_token)
        self.assertIsNone(repository.record_login(user=None, ip="127.0.0.1", success=False).user)
        with self.assertRaises(IntegrityError), transaction.atomic(), connection.cursor() as cursor:
            cursor.execute("DELETE FROM accounts.user_account WHERE id = %s", [self.account.pk])

    def test_migrations_created_exact_storage_tables_and_disallow_plain_password(self):
        with connection.cursor() as cursor:
            cursor.execute("SELECT tablename FROM pg_tables WHERE schemaname = 'accounts'")
            self.assertEqual(
                {row[0] for row in cursor.fetchall()},
                {"user_account", "user_session", "email_token", "login_log", "profile_name_revision"},
            )
        for invalid_hash in ("plain", "bcrypt_sha256$still-not-a-hash"):
            with self.subTest(invalid_hash=invalid_hash), self.assertRaises(IntegrityError), transaction.atomic():
                UserAccount.objects.filter(pk=self.account.pk).update(password_hash=invalid_hash)
