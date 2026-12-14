"""Оценки и постоянные параметры системы."""

from django.db import models
from django.utils import timezone


class GradeKind(models.TextChoices):
    TEACHER = "teacher", "Оценка преподавателя"
    REVIEW = "review", "Оценка в отзыве"


class Grade(models.Model):
    project = models.ForeignKey("projects.Project", on_delete=models.PROTECT)
    author = models.ForeignKey("accounts.UserAccount", on_delete=models.PROTECT)
    value = models.PositiveSmallIntegerField()
    kind = models.CharField(max_length=7, choices=GradeKind)
    comment = models.OneToOneField("projects.Comment", on_delete=models.PROTECT, null=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = 'moderation"."grade'
        constraints = [
            models.CheckConstraint(condition=models.Q(value__range=(1, 5)), name="grade_value_range"),
            models.CheckConstraint(condition=models.Q(kind__in=GradeKind.values), name="grade_kind_valid"),
            models.UniqueConstraint(fields=["project", "author"], name="grade_one_per_author"),
        ]


class SystemSetting(models.Model):
    key = models.CharField(max_length=60, primary_key=True)
    value = models.CharField(max_length=180)
    updated_by = models.ForeignKey("accounts.UserAccount", on_delete=models.PROTECT, null=True)
    updated_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = 'moderation"."system_setting'
