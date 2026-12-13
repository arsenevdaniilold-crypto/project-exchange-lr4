"""IAudit: запись изменений в транзакции вызывающего модуля."""

from .models import AuditLog


ACTION_CODES = {"create", "update", "delete", "cancel", "withdraw", "rollback"}
ENTITY_TYPES = {"account", "class", "class_member", "comment", "department", "grade", "project", "role", "subject"}
REASON_CODES = {"", "moderation_rejection", "unpublish", "user_request", "rule_violation", "retention"}
STATE_VALUES = {
    "status": {"pending", "active", "blocked", "closed", "deleted", "approved", "rejected", "withdrawn"},
    "role": {"admin", "moderator", "manager", "teacher", "student"},
    "kind": {"teacher", "review"},
    "best_mark": {"auto", "moderator"},
}
ID_FIELDS = {"class_id", "department_id", "group_id", "moderator_id", "project_id", "student_id", "subject_id", "user_id"}


def _validate_snapshot(snapshot):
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
        if key == "value" and type(value) is int and 1 <= value <= 5:
            continue
        raise ValueError("Недопустимое поле или значение журнала действий.")


def record(*, user_id, action, entity_type, entity_id, old_value=None, new_value=None, reason=""):
    """Записать технические значения, допустимые для журнала действий."""
    if action not in ACTION_CODES or entity_type not in ENTITY_TYPES or reason not in REASON_CODES:
        raise ValueError("Журнал принимает только установленные коды действий, объектов и причин.")
    _validate_snapshot(old_value)
    _validate_snapshot(new_value)
    return AuditLog.objects.create(
        user_id=user_id, action=action, entity_type=entity_type, entity_id=entity_id,
        old_value=old_value, new_value=new_value, reason=reason,
    )
