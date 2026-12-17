"""Ручная отметка лучшей работы и правило автоматического отбора."""

from decimal import Decimal

from django.core.exceptions import ObjectDoesNotExist, PermissionDenied, ValidationError
from django.db import transaction

from modules.audit.service import record
from modules.projects import moderation_api
from modules.projects.models import BestMark, ProjectStatus
from modules.projects.permissions import can_manage_project

from .repository import grade_totals, settings_for


def automatic_mark(project, rating, count):
    if project.status != ProjectStatus.APPROVED or rating is None:
        return None
    limits = {row.pk: row.value for row in settings_for(("catalog_min_rating", "catalog_min_grades"))}
    if rating >= Decimal(limits["catalog_min_rating"]) and count >= int(limits["catalog_min_grades"]):
        return BestMark.AUTO
    return None


@transaction.atomic
def change_manual_mark(*, user_id, project_id, selected):
    project = moderation_api.get_for_update(project_id)
    if project is None:
        raise ObjectDoesNotExist
    if not can_manage_project(user_id, project):
        raise PermissionDenied
    if project.status != ProjectStatus.APPROVED:
        raise ValidationError("Отметку можно изменить только у опубликованного проекта.")
    if selected:
        mark = BestMark.MODERATOR
    elif project.best_mark == BestMark.MODERATOR:
        count, _ = grade_totals(project_id)
        mark = automatic_mark(project, project.rating, count)
    else:
        return
    if project.best_mark != mark:
        moderation_api.set_best_mark(project_id, mark)
        record(user_id=user_id, action="update", entity_type="project", entity_id=project_id,
               old_value={"best_mark": project.best_mark}, new_value={"best_mark": mark})
