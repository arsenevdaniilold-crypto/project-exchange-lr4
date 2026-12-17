"""Таблицы проектов и обсуждений."""

from django.db import models
from django.db.models import Q
from django.utils import timezone

from common.uploads import ALLOWED_EXTENSIONS, MAX_DOCUMENT_SIZE


class ProjectStatus(models.TextChoices):
    PENDING = "pending", "Ожидает модерации"
    APPROVED = "approved", "Одобрен"
    REJECTED = "rejected", "Отклонён"
    WITHDRAWN = "withdrawn", "Снят с публикации"


class BestMark(models.TextChoices):
    AUTO = "auto", "Автоматически"
    MODERATOR = "moderator", "Модератором"


class Subject(models.Model):
    name = models.CharField(max_length=180, unique=True)

    class Meta:
        db_table = 'projects"."subject'
        ordering = ["name"]

    def __str__(self):
        return self.name


class Project(models.Model):
    author = models.ForeignKey("accounts.UserAccount", on_delete=models.PROTECT, related_name="authored_projects")
    study_class = models.ForeignKey("classes.StudyClass", on_delete=models.PROTECT, db_column="class_id")
    subject = models.ForeignKey(Subject, on_delete=models.PROTECT)
    title = models.CharField(max_length=180)
    topic = models.CharField(max_length=180)
    description = models.TextField()
    file_key = models.CharField(max_length=120, unique=True)
    file_name = models.CharField(max_length=255)
    file_format = models.CharField(max_length=4)
    file_size = models.PositiveIntegerField()
    status = models.CharField(max_length=9, choices=ProjectStatus, default=ProjectStatus.PENDING)
    moderator = models.ForeignKey("accounts.UserAccount", on_delete=models.PROTECT, null=True, related_name="moderated_projects")
    status_reason = models.CharField(max_length=500, default="", blank=True)
    rating = models.DecimalField(max_digits=3, decimal_places=2, null=True)
    best_mark = models.CharField(max_length=9, choices=BestMark, null=True)
    locked_by = models.ForeignKey("accounts.UserAccount", on_delete=models.PROTECT, null=True, related_name="locked_projects")
    locked_at = models.DateTimeField(null=True)
    lock_token = models.UUIDField(null=True, editable=False)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(default=timezone.now)
    archived_at = models.DateTimeField(null=True)

    class Meta:
        db_table = 'projects"."project'
        constraints = [
            models.CheckConstraint(
                condition=Q(file_format__in=sorted(suffix[1:] for suffix in ALLOWED_EXTENSIONS)),
                name="project_file_format_valid",
            ),
            models.CheckConstraint(condition=Q(file_size__range=(1, MAX_DOCUMENT_SIZE)), name="project_file_size_valid"),
            models.CheckConstraint(condition=Q(status__in=ProjectStatus.values), name="project_status_valid"),
            models.CheckConstraint(
                condition=Q(best_mark__isnull=True) | Q(best_mark__in=BestMark.values), name="project_best_mark_valid",
            ),
            models.CheckConstraint(condition=Q(rating__isnull=True) | Q(rating__range=(1, 5)), name="project_rating_valid"),
        ]
        indexes = [
            models.Index(fields=["subject", "-created_at", "-id"], name="published_project_subject_idx",
                         condition=Q(status="approved", archived_at__isnull=True)),
            models.Index(fields=["author", "-created_at", "-id"], name="active_project_author_idx",
                         condition=Q(archived_at__isnull=True)),
        ]


class ProjectRevision(models.Model):
    project = models.ForeignKey(Project, on_delete=models.PROTECT)
    editor = models.ForeignKey("accounts.UserAccount", on_delete=models.PROTECT)
    previous_values = models.JSONField()
    current_values = models.JSONField()
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = 'projects"."project_revision'
        indexes = [models.Index(fields=["project", "-created_at", "-id"], name="project_revision_history_idx")]


class Comment(models.Model):
    project = models.ForeignKey(Project, on_delete=models.PROTECT)
    author = models.ForeignKey("accounts.UserAccount", on_delete=models.PROTECT)
    body = models.TextField()
    is_grade_feedback = models.BooleanField(default=False)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = 'projects"."comment'


class ProjectLike(models.Model):
    pk = models.CompositePrimaryKey("project_id", "user_id")
    project = models.ForeignKey(Project, on_delete=models.PROTECT)
    user = models.ForeignKey("accounts.UserAccount", on_delete=models.PROTECT)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = 'projects"."project_like'
