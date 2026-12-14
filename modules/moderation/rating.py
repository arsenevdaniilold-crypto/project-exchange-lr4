"""Пересчёт среднего всех оценок проекта."""

from django.db import transaction

from modules.projects import moderation_api

from .repository import average_grade


@transaction.atomic
def recalculate_rating(project_id):
    if moderation_api.get_for_update(project_id) is None:
        raise moderation_api.ProjectChanged
    return moderation_api.set_rating(project_id, average_grade(project_id))
