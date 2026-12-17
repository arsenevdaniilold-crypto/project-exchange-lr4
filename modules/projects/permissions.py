"""Проверка прав по актуальному состоянию проекта."""

from modules.access import permissions
from modules.classes import service as classes

from .models import ProjectStatus


def can_view_project(user_id, project):
    if user_id is None or project.archived_at is not None:
        return False
    if project.status == ProjectStatus.APPROVED or project.author_id == user_id:
        return True
    if classes.is_teacher_of(user_id, project.study_class_id):
        return True
    classroom = classes.get_class(project.study_class_id)
    return classroom is not None and permissions.is_moderator(user_id, classroom.department_id)


def can_edit_project(user_id, project):
    if user_id is None or project.archived_at is not None:
        return False
    if project.author_id == user_id and project.status in (ProjectStatus.PENDING, ProjectStatus.REJECTED):
        return True
    classroom = classes.get_class(project.study_class_id)
    return classroom is not None and permissions.is_moderator(user_id, classroom.department_id)


def can_manage_project(user_id, project):
    if user_id is None or project.archived_at is not None:
        return False
    classroom = classes.get_class(project.study_class_id)
    return classroom is not None and permissions.is_moderator(user_id, classroom.department_id)
