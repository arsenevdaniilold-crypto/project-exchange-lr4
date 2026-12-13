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
def reserve_daily_upload():
    """Получить время новой записи, сохранив её до выхода из контекста."""
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(%s, %s)", (14038, 64))
        created_at = timezone.now()
        server_zone = timezone.get_default_timezone()
        upload_day = timezone.localdate(created_at, server_zone)
        start = datetime.combine(upload_day, time.min, tzinfo=server_zone)
        end = datetime.combine(upload_day + timedelta(days=1), time.min, tzinfo=server_zone)
        if count_uploads_between(start, end) >= settings.PROJECT_UPLOAD_DAILY_LIMIT:
            raise DailyUploadLimitReached()
        yield created_at
