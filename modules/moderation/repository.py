"""Хранение оценок и чтение параметров."""

from decimal import Decimal

from django.db.models import Count, Sum

from .models import Grade, GradeKind, SystemSetting


def grades_for(project_id):
    return Grade.objects.filter(project_id=project_id)


def find_grade(project_id, author_id):
    return grades_for(project_id).filter(author_id=author_id).first()


def comment_review_grade(project_id, comment_id):
    return grades_for(project_id).filter(comment_id=comment_id, kind=GradeKind.REVIEW).first()


def create_grade(*, project_id, author_id, value, kind, comment_id=None):
    return Grade.objects.create(
        project_id=project_id, author_id=author_id, value=value, kind=kind, comment_id=comment_id,
    )


def save_grade(grade, *, value, comment_id):
    grade.value = value
    grade.comment_id = comment_id
    grade.save(update_fields=["value", "comment"])
    return grade


def grades_for_projects(project_ids):
    return Grade.objects.filter(project_id__in=project_ids).order_by("created_at", "id")


def get_setting(key):
    return SystemSetting.objects.get(pk=key).value


def settings_for(keys, *, lock=False):
    rows = SystemSetting.objects.filter(pk__in=keys).order_by("pk")
    return rows.select_for_update() if lock else rows


def grade_totals(project_id):
    totals = grades_for(project_id).aggregate(count=Count("value"), total=Sum("value"))
    return totals["count"], totals["total"]


def average_grade(project_id, *, minimum_count=1):
    count, total = grade_totals(project_id)
    if count < minimum_count:
        return None
    return Decimal(total) / count


def public_averages(project_ids):
    grouped = (
        Grade.objects.filter(project_id__in=project_ids).order_by().values("project_id")
        .annotate(count=Count("value"), total=Sum("value")).filter(count__gte=2)
    )
    return {row["project_id"]: Decimal(row["total"]) / row["count"] for row in grouped}
