"""Параметры, общие для всех подразделений."""

from decimal import Decimal

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from modules.access.models import Role
from modules.access.permissions import has_role
from modules.audit.service import record

from .repository import settings_for


SETTING_IDS = {
    "catalog_min_rating": 1,
    "catalog_min_grades": 2,
    "project_lock_minutes": 3,
    "email_token_hours": 4,
}
# Эти пределы сохраняют срок в диапазоне, который можно прибавить к текущей дате.
MAX_SETTING_INTEGER = 1_000_000


def can_manage_settings(user_id):
    return has_role(user_id, Role.ADMIN, None)


def read_settings():
    return {row.pk: row.value for row in settings_for(SETTING_IDS)}


@transaction.atomic
def update_settings(*, user_id, catalog_min_rating, catalog_min_grades, project_lock_minutes, email_token_hours):
    if not can_manage_settings(user_id):
        raise PermissionDenied
    counts = {"catalog_min_grades": catalog_min_grades, "project_lock_minutes": project_lock_minutes,
              "email_token_hours": email_token_hours}
    if any(type(value) is not int or not 1 <= value <= MAX_SETTING_INTEGER for value in counts.values()):
        raise ValidationError("Число оценок и сроки должны быть положительными целыми числами.")
    if (not isinstance(catalog_min_rating, Decimal) or not catalog_min_rating.is_finite()
            or not 1 <= catalog_min_rating <= 5 or catalog_min_rating != catalog_min_rating.quantize(Decimal("0.01"))):
        raise ValidationError("Минимальный рейтинг должен быть от 1 до 5 с точностью до сотых.")
    values = {key: str(value) for key, value in counts.items()}
    values["catalog_min_rating"] = f"{catalog_min_rating:.2f}"
    now = timezone.now()
    for row in settings_for(values, lock=True):
        value = values[row.pk]
        if row.value == value:
            continue
        record(user_id=user_id, action="update", entity_type="system_setting", entity_id=SETTING_IDS[row.pk],
               old_value={row.pk: row.value}, new_value={row.pk: value})
        row.value = value
        row.updated_by_id = user_id
        row.updated_at = now
        row.save(update_fields=["value", "updated_by", "updated_at"])
