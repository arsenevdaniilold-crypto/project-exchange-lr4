"""Операции публичного обсуждения учебного проекта."""

from django.core.exceptions import ObjectDoesNotExist, PermissionDenied
from django.db import transaction

from modules.access import users
from modules.audit.service import record
from modules.notifications.models import NotificationType
from modules.notifications.service import notify

from . import moderation_api, repository
from .models import ProjectStatus
from .permissions import can_manage_project


def can_manage_comments(user_id, project):
    return can_manage_project(user_id, project)


@transaction.atomic
def publish_comment(*, user_id, project_id, body, review_value=None):
    project = moderation_api.get_for_update(project_id)
    if project is None:
        raise ObjectDoesNotExist
    if project.status != ProjectStatus.APPROVED:
        raise PermissionDenied
    comment = moderation_api.add_comment(project_id, user_id, body)
    if user_id != project.author_id:
        author = users.get_user(project.author_id)
        if author and author["email"]:
            if review_value is None:
                kind = NotificationType.COMMENT
                message = f"Новый комментарий к проекту «{project.title}»."
            else:
                kind = NotificationType.GRADE
                message = f"Новый отзыв к проекту «{project.title}» с оценкой {review_value} из 5."
            notify(recipient_id=author["id"], kind=kind, project_id=project_id, message=message)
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
