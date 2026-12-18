"""IProjects: запись результатов модерации и оценивания."""

from decimal import Decimal, ROUND_HALF_UP

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from . import repository
from .models import BestMark, Comment, Project, ProjectStatus


ALLOWED_TRANSITIONS = {
    ProjectStatus.PENDING: (ProjectStatus.APPROVED, ProjectStatus.REJECTED),
    ProjectStatus.APPROVED: (ProjectStatus.WITHDRAWN,),
}


class ProjectChanged(Exception):
    """Проект изменился либо недоступен для этой операции."""


def get_for_update(project_id):
    return repository.find_active_project(project_id, lock=True)


def change_status(*, project_id, expected_status, status, moderator_id, reason=""):
    if status not in ALLOWED_TRANSITIONS.get(expected_status, ()):
        raise ValidationError("Такой переход статуса запрещён.")
    reason = reason.strip()
    if status in (ProjectStatus.REJECTED, ProjectStatus.WITHDRAWN) and not reason:
        raise ValidationError("Укажите причину.")
    if len(reason) > 500:
        raise ValidationError("Причина должна содержать не больше 500 символов.")
    changed = repository.active_projects().filter(pk=project_id, status=expected_status).update(
        status=status, moderator_id=moderator_id, status_reason=reason, updated_at=timezone.now(),
    )
    if not changed:
        raise ProjectChanged


def set_rating(project_id, rating):
    if rating is not None:
        rating = Decimal(str(rating))
        if not rating.is_finite() or not Decimal(1) <= rating <= Decimal(5):
            raise ValidationError("Рейтинг должен быть от 1 до 5.")
        rating = rating.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if not repository.active_projects().filter(pk=project_id).update(rating=rating):
        raise ProjectChanged
    return rating


def set_best_mark(project_id, mark):
    if mark is not None and mark not in BestMark.values:
        raise ValidationError("Неизвестный тип отметки.")
    eligible = repository.active_projects() if mark is None else repository.published_projects()
    if not eligible.filter(pk=project_id).update(best_mark=mark):
        raise ProjectChanged


def _comment_body(body):
    body = body.strip()
    if not body or len(body) > 2000:
        raise ValidationError("Комментарий должен содержать от 1 до 2000 символов.")
    return body


@transaction.atomic
def add_comment(project_id, author_id, body, *, is_grade_feedback=False):
    body = _comment_body(body)
    if get_for_update(project_id) is None:
        raise ProjectChanged
    return Comment.objects.create(
        project_id=project_id, author_id=author_id, body=body, is_grade_feedback=is_grade_feedback,
    )


def update_grade_feedback(*, project_id, author_id, comment_id, body):
    updated = Comment.objects.filter(
        pk=comment_id, project_id=project_id, author_id=author_id,
        is_grade_feedback=True, project__archived_at__isnull=True,
    ).update(body=_comment_body(body))
    if not updated:
        raise ProjectChanged


def assigned_departments(moderator_id):
    return set(Project.objects.filter(moderator_id=moderator_id)
               .values_list("study_class__department_id", flat=True).distinct())


def reassign_moderator(previous_id, new_id):
    if not previous_id or not new_id or previous_id == new_id:
        raise ValidationError("Укажите двух разных модераторов.")
    return Project.objects.filter(moderator_id=previous_id).update(moderator_id=new_id, updated_at=timezone.now())
