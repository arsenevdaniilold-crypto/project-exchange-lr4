"""IAudit: запись изменений в транзакции вызывающего модуля."""

import re

from .models import AuditLog


ACTION_CODES = {"create", "update", "delete", "cancel", "withdraw", "rollback"}
ENTITY_TYPES = {"account", "class", "class_member", "comment", "department", "grade", "project", "role", "subject",
                "system_setting", "class_material", "directory_sync", "retention"}
REASON_CODES = {"", "moderation_rejection", "unpublish", "user_request", "rule_violation", "retention", "password_reset",
                "security", "departure", "administrative_decision"}
STATE_VALUES = {
    "status": {"pending", "active", "blocked", "closed", "deleted", "approved", "rejected", "withdrawn"},
    "role": {"admin", "moderator", "manager", "teacher", "student"},
    "kind": {"teacher", "review"},
    "best_mark": {"auto", "moderator"},
}
ID_FIELDS = {"class_id", "department_id", "group_id", "moderator_id", "profile_name_revision_id", "project_id",
             "revision_id", "student_id", "subject_id", "user_id", "source_log_id"}


def require_latest(entry):
    from django.core.exceptions import ValidationError

    later = AuditLog.objects.filter(entity_type=entry.entity_type, pk__gt=entry.pk)
    if entry.entity_type == "role":
        from django.db.models import Q

        state = entry.old_value or entry.new_value
        matching = Q(old_value__contains=state) | Q(new_value__contains=state)
        later = later.filter(Q(entity_id=entry.entity_id) | matching)
    else:
        later = later.filter(entity_id=entry.entity_id)
    if later.exists():
        raise ValidationError("После этой записи объект уже менялся. Откат недоступен.")


def _validate_snapshot(snapshot, entity_type):
    if snapshot is None:
        return
    if not isinstance(snapshot, dict):
        raise ValueError("Журнал принимает только словарь технических значений.")
    for key, value in snapshot.items():
        if key in STATE_VALUES and (value is None or isinstance(value, str) and value in STATE_VALUES[key]):
            continue
        if key in ID_FIELDS and (value is None or type(value) is int and value > 0):
            continue
        if key == "archived" and type(value) is bool:
            continue
        if key in {"project_count", "group_count", "account_count", "removed_count"} and type(value) is int and value >= 0:
            continue
        if key == "value" and type(value) is int and 1 <= value <= 5:
            continue
        if entity_type == "system_setting" and isinstance(value, str):
            if key == "catalog_min_rating" and re.fullmatch(r"[1-5](?:\.[0-9]{1,2})?", value):
                continue
            if key in {"catalog_min_grades", "project_lock_minutes", "email_token_hours"} and re.fullmatch(
                    r"[1-9][0-9]{0,6}", value):
                continue
        raise ValueError("Недопустимое поле или значение журнала действий.")


def record(*, user_id, action, entity_type, entity_id, old_value=None, new_value=None, reason=""):
    """Записать технические значения, допустимые для журнала действий."""
    if action not in ACTION_CODES or entity_type not in ENTITY_TYPES or reason not in REASON_CODES:
        raise ValueError("Журнал принимает только установленные коды действий, объектов и причин.")
    _validate_snapshot(old_value, entity_type)
    _validate_snapshot(new_value, entity_type)
    return AuditLog.objects.create(
        user_id=user_id, action=action, entity_type=entity_type, entity_id=entity_id,
        old_value=old_value, new_value=new_value, reason=reason,
    )
