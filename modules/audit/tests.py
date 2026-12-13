from django.db import DatabaseError, connection, transaction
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
                       old_value=previous, new_value=new, reason="Требуется доработка.")
        stored = AuditLog.objects.get(pk=event.pk)
        self.assertEqual(stored.user_id, actor.pk)
        self.assertEqual((stored.action, stored.entity_type, stored.entity_id), ("update", "project", 123))
        self.assertEqual((stored.old_value, stored.new_value), (previous, new))
        self.assertEqual(stored.reason, "Требуется доработка.")
        self.assertIsNotNone(stored.created_at)

    def test_record_rolls_back_with_outer_transaction(self):
        with self.assertRaises(RuntimeError), transaction.atomic():
            record(user_id=None, action="create", entity_type="project", entity_id=123)
            raise RuntimeError("Искусственный откат.")
        self.assertFalse(AuditLog.objects.exists())

    def test_postgres_rejects_update_and_delete(self):
        event = record(user_id=None, action="create", entity_type="project", entity_id=123)
        queries = [
            "UPDATE audit.audit_log SET action = 'update' WHERE id = %s",
            "DELETE FROM audit.audit_log WHERE id = %s",
        ]
        for operation in queries:
            with self.assertRaises(DatabaseError) as error, transaction.atomic(), connection.cursor() as cursor:
                cursor.execute(operation, (event.pk,))
            self.assertEqual(error.exception.__cause__.sqlstate, "42501")
        self.assertEqual(AuditLog.objects.get(pk=event.pk).action, "create")
