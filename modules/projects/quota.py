"""Сериализованное применение суточного лимита."""

from contextlib import contextmanager
from datetime import datetime, time, timedelta

from django.conf import settings
from django.db import connection, transaction
from django.utils import timezone

from .repository import count_uploads_between


class DailyUploadLimitReached(Exception):
    def __init__(self):
        super().__init__("Суточный лимит загрузок исчерпан. Попробуйте завтра.")


@contextmanager
def upload_lock(*, timeout=None):
    """Дождаться завершения другой транзакции загрузки."""
    with transaction.atomic():
        with connection.cursor() as cursor:
            if timeout is not None:
                cursor.execute("SELECT set_config('lock_timeout', %s, true)", (timeout,))
            cursor.execute("SELECT pg_advisory_xact_lock(%s, %s)", (14038, 64))
        yield


@contextmanager
def reserve_daily_upload():
    """Получить время новой записи, сохранив её до выхода из контекста."""
    with upload_lock():
        created_at = timezone.now()
        check_daily_upload(created_at)
        yield created_at


def check_daily_upload(at=None):
    server_zone = timezone.get_default_timezone()
    upload_day = timezone.localdate(at or timezone.now(), server_zone)
    start = datetime.combine(upload_day, time.min, tzinfo=server_zone)
    end = datetime.combine(upload_day + timedelta(days=1), time.min, tzinfo=server_zone)
    if count_uploads_between(start, end) >= settings.PROJECT_UPLOAD_DAILY_LIMIT:
        raise DailyUploadLimitReached()
