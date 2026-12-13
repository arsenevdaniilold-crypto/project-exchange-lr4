"""Неизменяемый журнал действий."""

from django.db import models
from django.utils import timezone


class AuditLog(models.Model):
    user = models.ForeignKey("accounts.UserAccount", on_delete=models.PROTECT, null=True)
    action = models.CharField(max_length=32)
    entity_type = models.CharField(max_length=32)
    entity_id = models.PositiveBigIntegerField()
    old_value = models.JSONField(null=True)
    new_value = models.JSONField(null=True)
    reason = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = 'audit"."audit_log'
        indexes = [models.Index(fields=["entity_type", "entity_id", "-created_at"], name="audit_entity_history_idx")]
