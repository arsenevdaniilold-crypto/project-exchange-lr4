from django.core.exceptions import ObjectDoesNotExist, PermissionDenied
from django.db import transaction

from modules.access import users
from modules.notifications.models import NotificationType
from modules.notifications.service import notify

from .models import ProjectLike, ProjectStatus
from .moderation_api import get_for_update


def project_likes(project_id):
    return ProjectLike.objects.filter(project_id=project_id)


@transaction.atomic
def set_project_like(*, project_id, user_id, selected):
    project = get_for_update(project_id)
    if project is None:
        raise ObjectDoesNotExist
    if project.author_id == user_id or project.status != ProjectStatus.APPROVED:
        raise PermissionDenied
    marks = project_likes(project_id)
    if not selected:
        marks.filter(user_id=user_id).delete()
        return
    _, created = marks.get_or_create(project_id=project_id, user_id=user_id)
    if created:
        author = users.get_user(project.author_id)
        if author and author["email"]:
            notify(recipient_id=author["id"], kind=NotificationType.LIKE, project_id=project_id,
                   message=f"Проект «{project.title}» получил отметку «Нравится».")
