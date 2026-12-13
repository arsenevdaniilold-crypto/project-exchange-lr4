from django.db import transaction
from django.test import TestCase
from django.utils import timezone

from modules.accounts.models import UserAccount

from .models import AuditLog
from .service import record


class AuditTests(TestCase):
    def test_record_saves_values_and_actor(self):
        actor = UserAccount.objects.create(pd_consent_at=timezone.now(), status="active")
        previous = {"status": "pending"}
        new = {"status": "rejected"}
        event = record(user_id=actor.pk, action="update", entity_type="project", entity_id=123,
                       old_value=previous, new_value=new, reason="moderation_rejection")
        stored = AuditLog.objects.get(pk=event.pk)
        self.assertEqual(stored.user_id, actor.pk)
        self.assertEqual((stored.action, stored.entity_type, stored.entity_id), ("update", "project", 123))
        self.assertEqual((stored.old_value, stored.new_value), (previous, new))
        self.assertEqual(stored.reason, "moderation_rejection")
        self.assertIsNotNone(stored.created_at)

    def test_record_rolls_back_with_outer_transaction(self):
        with self.assertRaises(RuntimeError), transaction.atomic():
            record(user_id=None, action="create", entity_type="project", entity_id=123)
            raise RuntimeError("Искусственный откат.")
        self.assertFalse(AuditLog.objects.exists())

    def test_does_not_store_arbitrary_text_or_nested_profile_data(self):
        for invalid in (
            {"reason": "Тестовый пользователь student@example.test"},
            {"old_value": {"email": "student@example.test"}},
            {"new_value": {"status": {"password": "test-secret"}}},
            {"new_value": {"status": "student@example.test"}},
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                record(user_id=None, action="update", entity_type="account", entity_id=123, **invalid)
        self.assertFalse(AuditLog.objects.exists())
