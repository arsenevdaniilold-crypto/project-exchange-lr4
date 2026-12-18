"""Безопасное описание сбоев и ограничение оповещений."""

from datetime import timedelta
from enum import Enum

from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.db import DatabaseError, connection, transaction
from django.utils import timezone

from modules.access import users
from modules.access.models import Role
from modules.notifications.models import NotificationType
from modules.notifications.service import notify

from .models import ErrorLog


class OperationError(Enum):
    DIRECTORY_SYNC_FAILED = ("directory", "Не удалось сверить состав учебных групп.")
    STORAGE_UNAVAILABLE = ("storage", "Хранилище файлов недоступно.")
    STORAGE_CLEANUP_FAILED = ("storage", "Не удалось удалить несвязанный объект хранилища.")
    PROJECT_SAVE_FAILED = ("projects", "Не удалось сохранить проект.")
    SCHEDULED_JOB_FAILED = ("scheduler", "Ошибка выполнения фоновой задачи.")
    MAIL_DELIVERY_FAILED = ("mail", "Почтовая очередь не смогла отправить одно или несколько писем.")


@transaction.atomic
def report_error(kind, *, actor_id=None):
    if not isinstance(kind, OperationError):
        raise ValueError("Для журнала ошибок требуется системный код.")
    source, description = kind.value
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(%s, hashtext(%s))", (14038, source))
    created_at = timezone.now()
    error = ErrorLog.objects.create(user_id=actor_id, source=source, description=description, created_at=created_at)
    recent = ErrorLog.objects.filter(source=source, alerted=True, created_at__gt=created_at - timedelta(minutes=10))
    if recent.exists():
        return error

    try:
        with transaction.atomic():
            administrators = users.get_users_with_role(Role.ADMIN, None)
    except DatabaseError:
        return error

    for administrator in administrators:
        try:
            notify(recipient_id=administrator["id"], kind=NotificationType.ADMIN_ALERT)
        except (DatabaseError, ObjectDoesNotExist, ValidationError):
            continue
        error.alerted = True
    if error.alerted:
        error.save(update_fields=["alerted"])
    return error
