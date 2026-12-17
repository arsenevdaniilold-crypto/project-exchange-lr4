"""Пересчёт среднего всех оценок проекта."""

from decimal import Decimal

from django.db import transaction

from modules.projects import moderation_api
from modules.projects.models import BestMark

from .marks import automatic_mark
from .repository import grade_totals


@transaction.atomic
def recalculate_rating(project_id):
    project = moderation_api.get_for_update(project_id)
    if project is None:
        raise moderation_api.ProjectChanged
    count, total = grade_totals(project_id)
    rating = moderation_api.set_rating(project_id, Decimal(total) / count if count else None)
    if project.best_mark != BestMark.MODERATOR:
        mark = automatic_mark(project, rating, count)
        if project.best_mark != mark:
            moderation_api.set_best_mark(project_id, mark)
    return rating
