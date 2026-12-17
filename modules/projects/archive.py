from django.core.exceptions import ObjectDoesNotExist, PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import TextChoices
from django.utils import timezone

from modules.audit.service import record

from .models import Comment, ProjectStatus
from .moderation_api import get_for_update
from .permissions import can_manage_project


class ArchiveReason(TextChoices):
    USER_REQUEST = "user_request", "Запрос пользователя"
    RULE_VIOLATION = "rule_violation", "Нарушение правил публикации"


def can_cancel_project(user_id, project):
    return (
        project.archived_at is None and project.author_id == user_id
        and project.status in (ProjectStatus.PENDING, ProjectStatus.REJECTED)
        and not Comment.objects.filter(project_id=project.pk).exists()
    )


@transaction.atomic
def archive_project(*, project_id, user_id, cancel=False, reason=None):
    project = get_for_update(project_id)
    if project is None:
        raise ObjectDoesNotExist
    if cancel:
        if not can_cancel_project(user_id, project):
            raise PermissionDenied
        reason = ArchiveReason.USER_REQUEST
    else:
        if not can_manage_project(user_id, project):
            raise PermissionDenied
        if reason not in ArchiveReason.values:
            raise ValidationError("Выберите основание архивирования.")
    project.archived_at = timezone.now()
    project.save(update_fields=["archived_at"])
    record(user_id=user_id, action="cancel" if cancel else "delete", entity_type="project", entity_id=project.pk,
           old_value={"status": project.status, "archived": False},
           new_value={"status": project.status, "archived": True}, reason=reason)
