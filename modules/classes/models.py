"""Данные учебных классов и принадлежности к ним."""

from django.db import models
from django.utils import timezone


class MembershipRole(models.TextChoices):
    TEACHER = "teacher", "Преподаватель"
    STUDENT = "student", "Студент"


class StudyClass(models.Model):
    name = models.CharField(max_length=180)
    department = models.ForeignKey("access.Department", on_delete=models.PROTECT)
    created_by = models.ForeignKey("accounts.UserAccount", on_delete=models.PROTECT)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = 'classes"."study_class'

    def __str__(self):
        return self.name


class ClassMember(models.Model):
    pk = models.CompositePrimaryKey("study_class_id", "user_id")
    study_class = models.ForeignKey(StudyClass, on_delete=models.PROTECT, db_column="class_id")
    user = models.ForeignKey("accounts.UserAccount", on_delete=models.PROTECT)
    member_role = models.CharField(max_length=7, choices=MembershipRole)

    class Meta:
        db_table = 'classes"."class_member'
        constraints = [
            models.CheckConstraint(
                condition=models.Q(member_role__in=MembershipRole.values), name="class_member_role_valid",
            ),
        ]


class ClassMaterial(models.Model):
    file_name = models.CharField(max_length=255, default="")
    study_class = models.ForeignKey(StudyClass, on_delete=models.PROTECT, db_column="class_id")
    title = models.CharField(max_length=180)
    file_key = models.CharField(max_length=120, unique=True)
    uploaded_by = models.ForeignKey("accounts.UserAccount", on_delete=models.PROTECT)
    uploaded_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = 'classes"."class_material'
