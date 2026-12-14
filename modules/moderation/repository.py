"""Хранение оценок и чтение параметров."""

from decimal import Decimal

from django.db.models import Count, Sum

from .models import Grade, SystemSetting


def grades_for(project_id):
    return Grade.objects.filter(project_id=project_id)


def find_grade(project_id, author_id):
    return grades_for(project_id).filter(author_id=author_id).first()


def create_grade(*, project_id, author_id, value, kind, comment_id=None):
    return Grade.objects.create(
        project_id=project_id, author_id=author_id, value=value, kind=kind, comment_id=comment_id,
    )


def get_setting(key):
    return SystemSetting.objects.get(pk=key).value


def average_grade(project_id):
    grades = grades_for(project_id).aggregate(count=Count("value"), total=Sum("value"))
    if not grades["count"]:
        return None
    return Decimal(grades["total"]) / grades["count"]
