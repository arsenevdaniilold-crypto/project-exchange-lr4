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


class ErrorLog(models.Model):
    user = models.ForeignKey("accounts.UserAccount", on_delete=models.PROTECT, null=True)
    source = models.CharField(max_length=32)
    description = models.CharField(max_length=180)
    created_at = models.DateTimeField(default=timezone.now)
    alerted = models.BooleanField(default=False)

    class Meta:
        db_table = 'audit"."error_log'
        indexes = [models.Index(fields=["source", "-created_at"], condition=models.Q(alerted=True),
                                name="error_alert_history_idx")]


class ScheduledRun(models.Model):
    class Outcome(models.TextChoices):
        RUNNING = "running", "Выполняется"
        SUCCEEDED = "succeeded", "Выполнена"
        FAILED = "failed", "Ошибка"

    job = models.CharField(max_length=80)
    scheduled_at = models.DateTimeField()
    started_at = models.DateTimeField(default=timezone.now)
    finished_at = models.DateTimeField(null=True)
    outcome = models.CharField(max_length=9, choices=Outcome, default=Outcome.RUNNING)

    class Meta:
        db_table = 'audit"."scheduled_run'
        constraints = [models.UniqueConstraint(fields=["job", "scheduled_at"], name="scheduled_job_unique_slot")]
