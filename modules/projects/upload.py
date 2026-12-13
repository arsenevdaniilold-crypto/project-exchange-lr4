"""Подготовка, сохранение и компенсация загрузки."""

import logging
from pathlib import PureWindowsPath

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import DatabaseError, transaction
from django.views.decorators.debug import sensitive_variables

from common.uploads import validate_document
from integrations.storage import StorageUnavailable, new_file_key, storage_from_environment
from modules.access import users
from modules.access.models import Role
from modules.audit.errors import OperationError, report_error
from modules.audit.service import record
from modules.classes import service as classes
from modules.notifications.models import NotificationType
from modules.notifications.service import notify

from . import repository
from .models import ProjectStatus
from .quota import check_daily_upload, reserve_daily_upload, upload_lock


logger = logging.getLogger(__name__)


class ProjectUploadFailed(Exception):
    def __init__(self):
        super().__init__("Не удалось сохранить проект. Повторите загрузку позже.")


def _report(kind, author_id):
    try:
        report_error(kind, actor_id=author_id)
    except DatabaseError:
        logger.error("Не удалось записать системное событие загрузки в PostgreSQL.")


def _compensate(storage, file_key, author_id, *, verify_project):
    try:
        if verify_project:
            with upload_lock(timeout="3s"):
                if repository.project_has_file(file_key):
                    return
        storage.delete(file_key)
    except (DatabaseError, StorageUnavailable):
        _report(OperationError.STORAGE_CLEANUP_FAILED, author_id)


@sensitive_variables()
def upload_project(*, author_id, class_id, subject_id, title, topic, description, attachment):
    if classes.find_class_for_student(author_id, class_id) is None:
        raise PermissionDenied
    if not repository.subjects().filter(pk=subject_id).exists():
        raise ValidationError("Выберите предмет из списка.")
    file_name = PureWindowsPath(attachment.name).name
    validate_document(file_name, attachment)
    check_daily_upload()
    file_key = new_file_key()
    try:
        storage = storage_from_environment()
        attachment.seek(0)
        storage.put(file_key, attachment)
    except StorageUnavailable:
        _report(OperationError.STORAGE_UNAVAILABLE, author_id)
        raise

    try:
        return _save_project(
            author_id=author_id, class_id=class_id, subject_id=subject_id,
            title=title, topic=topic, description=description, file_key=file_key, file_name=file_name,
            file_size=attachment.size,
        )
    except Exception as error:
        _compensate(storage, file_key, author_id, verify_project=isinstance(error, DatabaseError))
        if isinstance(error, DatabaseError):
            _report(OperationError.PROJECT_SAVE_FAILED, author_id)
            raise ProjectUploadFailed() from error
        raise


@sensitive_variables()
@transaction.atomic(durable=True)
def _save_project(*, author_id, class_id, subject_id, title, topic, description, file_key, file_name, file_size):
    classroom = classes.find_class_for_student(author_id, class_id, lock=True)
    if classroom is None:
        raise PermissionDenied
    with reserve_daily_upload() as created_at:
        project = repository.create_project(
            author_id=author_id, study_class_id=class_id, subject_id=subject_id, title=title, topic=topic,
            description=description, file_key=file_key, file_name=file_name,
            file_format=PureWindowsPath(file_name).suffix.lower()[1:], file_size=file_size, created_at=created_at,
            updated_at=created_at,
        )
        for moderator in users.get_users_with_role(Role.MODERATOR, classroom.department_id):
            if moderator["email"]:
                notify(recipient_id=moderator["id"], kind=NotificationType.MODERATION, project_id=project.pk)
        record(
            user_id=author_id, action="create", entity_type="project", entity_id=project.pk,
            new_value={"class_id": class_id, "subject_id": subject_id, "status": ProjectStatus.PENDING},
        )
        return project
