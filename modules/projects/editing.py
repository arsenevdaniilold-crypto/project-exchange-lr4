"""Блокировка, сохранение и история метаданных проекта."""

from datetime import timedelta
from uuid import uuid4

from django.core.exceptions import ObjectDoesNotExist, PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from modules.access import users
from modules.audit.service import record, require_latest
from modules.access.models import Role
from modules.access.permissions import has_role
from modules.notifications.models import NotificationType
from modules.notifications.service import notify

from . import repository
from .models import ProjectRevision
from .permissions import can_edit_project, can_manage_project


class EditLockUnavailable(Exception):
    def __init__(self, project, owner_id=None):
        self.project = project
        self.owner_id = owner_id


def _editable_project(user_id, project_id, *, lock=False):
    project = repository.find_active_project(project_id, lock=lock)
    if project is None:
        raise ObjectDoesNotExist
    if not can_edit_project(user_id, project):
        raise PermissionDenied
    return project


def _lock_owner(project, now, duration_minutes):
    if project.lock_token and project.locked_at and project.locked_at > now - timedelta(minutes=duration_minutes):
        return project.locked_by_id
    return None


def _require_lock(project, user_id, now, duration_minutes, lock_key):
    owner = _lock_owner(project, now, duration_minutes)
    if owner != user_id or not project.lock_token or str(project.lock_token) != lock_key:
        raise EditLockUnavailable(project, owner)


@transaction.atomic
def acquire_lock(*, user_id, project_id, duration_minutes):
    project = _editable_project(user_id, project_id, lock=True)
    now = timezone.now()
    owner = _lock_owner(project, now, duration_minutes)
    if owner not in (None, user_id):
        raise EditLockUnavailable(project, owner)
    project.locked_by_id = user_id
    project.locked_at = now
    project.lock_token = uuid4()
    project.save(update_fields=["locked_by", "locked_at", "lock_token"])


def open_editor(*, user_id, project_id, duration_minutes):
    project = _editable_project(user_id, project_id)
    owner = _lock_owner(project, timezone.now(), duration_minutes)
    if owner != user_id or not project.lock_token:
        raise EditLockUnavailable(project, owner)
    return project


@transaction.atomic
def renew_lock(*, user_id, project_id, duration_minutes, lock_key):
    project = _editable_project(user_id, project_id, lock=True)
    now = timezone.now()
    _require_lock(project, user_id, now, duration_minutes, lock_key)
    project.locked_at = now
    project.save(update_fields=["locked_at"])


@transaction.atomic
def finish_edit(*, user_id, project_id, duration_minutes, lock_key, changes=None):
    project = _editable_project(user_id, project_id, lock=True)
    now = timezone.now()
    _require_lock(project, user_id, now, duration_minutes, lock_key)
    updated_fields = ["locked_by", "locked_at", "lock_token"]
    if changes is not None:
        updated_fields += _save_revision(project, user_id, now, **changes)
    project.locked_by_id = None
    project.locked_at = None
    project.lock_token = None
    project.save(update_fields=updated_fields)


def _save_revision(project, editor_id, now, *, subject_id, title, topic, description):
    subject = repository.subjects().filter(pk=subject_id).first()
    if subject is None:
        raise ValidationError("Выбранный предмет больше недоступен.")
    changed = {field: value for field, value in {"title": title, "topic": topic, "description": description}.items()
               if getattr(project, field) != value}
    previous = {field: getattr(project, field) for field in changed}
    current = changed.copy()
    if project.subject_id != subject.id:
        changed["subject"] = subject
        previous["subject"] = {"id": project.subject_id, "name": project.subject.name}
        current["subject"] = {"id": subject.pk, "name": subject.name}
    if not changed:
        return []
    revision = ProjectRevision.objects.create(project=project, editor_id=editor_id, previous_values=previous,
                                              current_values=current, created_at=now)
    record(user_id=editor_id, action="update", entity_type="project", entity_id=project.pk,
           new_value={"revision_id": revision.pk})
    for field, value in changed.items():
        setattr(project, field, value)
    project.updated_at = now
    if editor_id != project.author_id:
        author = users.get_user(project.author_id)
        if author and author["email"]:
            notify(recipient_id=author["id"], kind=NotificationType.PROJECT_UPDATED, project_id=project.pk,
                   message=f"Обновлены данные проекта «{project.title}».")
    return [*changed, "updated_at"]


def project_history(user_id, project_id):
    project = repository.find_active_project(project_id)
    if project is None:
        raise ObjectDoesNotExist
    if not can_manage_project(user_id, project):
        raise PermissionDenied
    return project, repository.revisions_for_project(project_id)


@transaction.atomic
def restore_revision(admin_id, entry, duration_minutes):
    project = _editable_project(admin_id, entry.entity_id, lock=True)
    if not has_role(admin_id, Role.ADMIN, project.study_class.department_id):
        raise PermissionDenied
    require_latest(entry)
    now = timezone.now()
    if _lock_owner(project, now, duration_minutes):
        raise ValidationError("Проект сейчас редактируется. Дождитесь окончания редактирования.")
    revision = repository.revisions_for_project(project.pk).get(pk=entry.new_value["revision_id"])
    values = revision.previous_values
    changes = {key: values.get(key, getattr(project, key)) for key in ("title", "topic", "description")}
    changes["subject_id"] = values["subject"]["id"] if "subject" in values else project.subject_id
    fields = _save_revision(project, admin_id, now, **changes)
    if not fields:
        raise ValidationError("Прежние значения уже восстановлены.")
    project.save(update_fields=fields)
    record(user_id=admin_id, action="rollback", entity_type="project", entity_id=project.pk,
           new_value={"source_log_id": entry.pk})
