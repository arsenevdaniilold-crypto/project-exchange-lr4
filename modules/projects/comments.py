"""Операции публичного обсуждения учебного проекта."""

from django.core.exceptions import ObjectDoesNotExist, PermissionDenied
from django.db import transaction

from modules.access import permissions, users
from modules.audit.service import record
from modules.classes import service as classes
from modules.notifications.models import NotificationType
from modules.notifications.service import notify

from . import moderation_api, repository
from .models import ProjectStatus


def can_manage_comments(user_id, project):
    classroom = classes.get_class(project.study_class_id)
    return classroom is not None and permissions.is_moderator(user_id, classroom.department_id)


@transaction.atomic
def publish_comment(*, user_id, project_id, body):
    project = moderation_api.get_for_update(project_id)
    if project is None:
        raise ObjectDoesNotExist
    if project.status != ProjectStatus.APPROVED:
        raise PermissionDenied
    comment = moderation_api.add_comment(project_id, user_id, body)
    if user_id != project.author_id:
        author = users.get_user(project.author_id)
        if author and author["email"]:
            notify(recipient_id=author["id"], kind=NotificationType.COMMENT, project_id=project_id,
                   message=f"Новый комментарий к проекту «{project.title}».")
    record(user_id=user_id, action="create", entity_type="comment", entity_id=comment.pk,
           new_value={"project_id": project_id})
    return comment, can_manage_comments(user_id, project)


@transaction.atomic
def remove_comment(*, user_id, project_id, comment_id):
    project = moderation_api.get_for_update(project_id)
    if project is None:
        raise ObjectDoesNotExist
    if not can_manage_comments(user_id, project):
        raise PermissionDenied
    if not repository.remove_public_comment(project_id, comment_id):
        raise ObjectDoesNotExist
    record(user_id=user_id, action="delete", entity_type="comment", entity_id=comment_id,
           old_value={"project_id": project_id})
