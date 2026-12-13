"""Подразделения, синхронизируемые группы и назначения ролей."""

from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower
from django.utils import timezone


class DepartmentLevel(models.TextChoices):
    UNIVERSITY = "university", "Университет"
    FACULTY = "faculty", "Факультет"
    CHAIR = "chair", "Кафедра"


class Role(models.TextChoices):
    ADMIN = "admin", "Администратор"
    TEACHER = "teacher", "Преподаватель"
    MODERATOR = "moderator", "Модератор"
    MANAGER = "manager", "Руководитель"


class Department(models.Model):
    name = models.CharField(max_length=180)
    level = models.CharField(max_length=10, choices=DepartmentLevel)
    parent = models.ForeignKey("self", on_delete=models.PROTECT, null=True, related_name="children")

    class Meta:
        db_table = 'access_control"."department'
        constraints = [
            models.UniqueConstraint(fields=["level"], condition=Q(level="university"), name="single_university"),
            models.CheckConstraint(
                condition=Q(level="university", parent__isnull=True)
                | Q(level__in=("faculty", "chair"), parent__isnull=False),
                name="department_parent_required",
            ),
        ]

    def __str__(self):
        return self.name


class StudyGroup(models.Model):
    name = models.CharField(max_length=80)
    ad_dn = models.CharField(max_length=512)
    department = models.ForeignKey(Department, on_delete=models.PROTECT)

    class Meta:
        db_table = 'access_control"."study_group'
        constraints = [models.UniqueConstraint(Lower("ad_dn"), name="study_group_ad_dn_ci")]


class UserRole(models.Model):
    user = models.ForeignKey("accounts.UserAccount", on_delete=models.PROTECT, related_name="assigned_roles")
    role = models.CharField(max_length=10, choices=Role)
    department = models.ForeignKey(Department, on_delete=models.PROTECT, null=True)
    granted_by = models.ForeignKey("accounts.UserAccount", on_delete=models.PROTECT, null=True, related_name="granted_roles")
    granted_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = 'access_control"."user_role'
        constraints = [
            models.CheckConstraint(condition=Q(role__in=Role.values), name="user_role_valid"),
            models.UniqueConstraint(
                fields=["user", "role", "department"], nulls_distinct=False, name="user_role_unique_scope",
            ),
        ]
