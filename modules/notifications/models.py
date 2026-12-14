"""Уведомления и почтовая очередь."""

from django.db import models
from django.utils import timezone


class NotificationType(models.TextChoices):
    COMMENT = "comment", "Новый комментарий"
    LIKE = "like", "Новая отметка «Нравится»"
    GRADE = "grade", "Выставлена оценка"
    MODERATION = "moderation", "Событие модерации проекта"
    PROJECT_UPDATED = "project_updated", "Учебный проект обновлён"
    BLOCK = "block", "Учётная запись заблокирована"
    ADMIN_ALERT = "admin_alert", "Системное уведомление"


class EmailStatus(models.TextChoices):
    QUEUED = "queued", "В очереди"
    SENT = "sent", "Отправлено"
    FAILED = "failed", "Не доставлено"


class Notification(models.Model):
    recipient = models.ForeignKey("accounts.UserAccount", on_delete=models.PROTECT)
    type = models.CharField(max_length=15, choices=NotificationType)
    project = models.ForeignKey("projects.Project", on_delete=models.PROTECT, null=True)
    message = models.CharField(max_length=1000, blank=True, default="")
    created_at = models.DateTimeField(default=timezone.now)
    is_read = models.BooleanField(default=False)

    class Meta:
        db_table = 'notifications"."notification'
        constraints = [models.CheckConstraint(condition=models.Q(type__in=NotificationType.values),
                                              name="notification_type_valid")]


class EmailOutbox(models.Model):
    to_address = models.EmailField()
    subject = models.CharField(max_length=180)
    body = models.TextField()
    html_body = models.TextField(blank=True, default="")
    is_encrypted = models.BooleanField(default=False)
    status = models.CharField(max_length=6, choices=EmailStatus, default=EmailStatus.QUEUED)
    attempts = models.PositiveIntegerField(default=0)
    next_try_at = models.DateTimeField(default=timezone.now)
    notification = models.ForeignKey(Notification, on_delete=models.PROTECT, null=True)
    created_at = models.DateTimeField(default=timezone.now)
    sent_at = models.DateTimeField(null=True)

    class Meta:
        db_table = 'notifications"."email_outbox'
        constraints = [models.CheckConstraint(condition=models.Q(status__in=EmailStatus.values),
                                              name="outbox_status_valid")]
        indexes = [models.Index(fields=["next_try_at", "id"], condition=models.Q(status="queued"),
                                name="outbox_ready_idx")]
