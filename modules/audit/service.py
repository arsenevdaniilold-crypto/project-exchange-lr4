"""IAudit: запись изменений в транзакции вызывающего модуля."""

from .models import AuditLog


def record(*, user_id, action, entity_type, entity_id, old_value=None, new_value=None, reason=""):
    """Записать технические значения, допустимые для журнала действий."""
    return AuditLog.objects.create(
        user_id=user_id, action=action, entity_type=entity_type, entity_id=entity_id,
        old_value=old_value, new_value=new_value, reason=reason,
    )
