"""Очередь и решения модерации."""

from django.core.exceptions import ObjectDoesNotExist, PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import TextChoices

from modules.access import permissions, users
from modules.access.models import Role
from modules.audit.service import record
from modules.classes import service as classes
from modules.notifications.models import NotificationType
from modules.notifications.service import notify
from modules.projects import moderation_api, queries
from modules.projects.models import ProjectStatus


class WithdrawalReason(TextChoices):
    RULE_VIOLATION = "rule_violation", "Нарушение правил публикации"
    USER_REQUEST = "user_request", "Запрос пользователя"
    OTHER = "unpublish", "Другая причина"


def moderation_department_ids(moderator_id):
    return {
        department["id"]
        for role in (Role.MODERATOR, Role.ADMIN)
        for department in permissions.departments_for_role(moderator_id, role)
    }


def pending_for(moderator_id):
    department_ids = moderation_department_ids(moderator_id)
    if not department_ids:
        raise PermissionDenied
    return queries.pending_projects(classes.get_class_ids_in(department_ids))


def _read_in_scope(moderator_id, project):
    if project is None:
        raise ObjectDoesNotExist
    classroom = classes.get_class(project.study_class_id)
    if classroom is None or not permissions.is_moderator(moderator_id, classroom.department_id):
        raise PermissionDenied
    return project


def read_for_review(moderator_id, project_id):
    return _read_in_scope(moderator_id, queries.find_active_project(project_id))


def _lock_moderator(moderator_id):
    if users.lock_active_user(moderator_id) is None:
        raise PermissionDenied


@transaction.atomic
def decide(*, moderator_id, project_id, status, reason=""):
    _lock_moderator(moderator_id)
    project = _read_in_scope(moderator_id, moderation_api.get_for_update(project_id))
    if project.status != ProjectStatus.PENDING:
        raise moderation_api.ProjectChanged
    if status not in (ProjectStatus.APPROVED, ProjectStatus.REJECTED):
        raise ValidationError("Выберите решение модерации.")
    reason = reason if status == ProjectStatus.REJECTED else ""
    moderation_api.change_status(
        project_id=project.pk, expected_status=ProjectStatus.PENDING, status=status,
        moderator_id=moderator_id, reason=reason,
    )
    recipients = {project.author_id}
    if status == ProjectStatus.APPROVED:
        recipients.update(classes.get_teacher_ids(project.study_class_id))
        message = f"Проект «{project.title}» одобрен."
    else:
        message = f"Проект «{project.title}» отклонён. Причина: {reason.strip()}"
    for recipient in users.get_active_users(recipients):
        if recipient["email"]:
            notify(recipient_id=recipient["id"], kind=NotificationType.MODERATION, project_id=project.pk, message=message)
    record(
        user_id=moderator_id, action="update", entity_type="project", entity_id=project.pk,
        old_value={"status": project.status, "moderator_id": project.moderator_id},
        new_value={"status": status, "moderator_id": moderator_id},
        reason="moderation_rejection" if status == ProjectStatus.REJECTED else "",
    )


@transaction.atomic
def withdraw(*, moderator_id, project_id, reason, category):
    _lock_moderator(moderator_id)
    project = _read_in_scope(moderator_id, moderation_api.get_for_update(project_id))
    if category not in WithdrawalReason.values:
        raise ValidationError("Выберите основание снятия.")
    moderation_api.change_status(
        project_id=project.pk, expected_status=ProjectStatus.APPROVED, status=ProjectStatus.WITHDRAWN,
        moderator_id=moderator_id, reason=reason,
    )
    author = users.get_user(project.author_id)
    if author and author["email"]:
        notify(recipient_id=author["id"], kind=NotificationType.MODERATION, project_id=project.pk,
               message=f"Проект «{project.title}» снят с публикации. Причина: {reason.strip()}")
    record(user_id=moderator_id, action="withdraw", entity_type="project", entity_id=project.pk,
           old_value={"status": "approved", "moderator_id": project.moderator_id},
           new_value={"status": "withdrawn", "moderator_id": moderator_id}, reason=category)
