from django.db import models
from django.utils import timezone


class ActivityReport(models.Model):
    class Kind(models.TextChoices):
        MANUAL = "manual", "По запросу"
        WEEK = "week", "За неделю"
        MONTH = "month", "За месяц"

    department = models.ForeignKey("access.Department", on_delete=models.PROTECT)
    start = models.DateField()
    end = models.DateField()
    kind = models.CharField(max_length=8, choices=Kind)
    created_at = models.DateTimeField(default=timezone.now)
    projects = models.PositiveIntegerField()
    comments = models.PositiveIntegerField()
    likes = models.PositiveIntegerField()
    grades = models.PositiveIntegerField()
    decisions = models.PositiveIntegerField()

    class Meta:
        db_table = 'reports"."activity_report'
        ordering = ["-created_at", "-pk"]
        constraints = [
            models.CheckConstraint(condition=models.Q(end__gte=models.F("start")), name="report_ordered_period"),
            models.UniqueConstraint(fields=["department", "start", "end"],
                                    condition=~models.Q(kind="manual"), name="unique_scheduled_report"),
        ]
