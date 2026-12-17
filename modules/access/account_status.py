"""Административные изменения состояния учётной записи."""

from django.core.exceptions import ObjectDoesNotExist, PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import TextChoices
from django.utils import timezone

from modules.accounts.models import AccountStatus, EmailToken
from modules.accounts.repository import end_sessions, invalidate_email_tokens, lock_account
from modules.audit.service import record
from modules.notifications.models import NotificationType
from modules.notifications.service import notify

from .administration import can_change_account_status, has_other_university_admin, lock_university_scope
from .models import Role
from .permissions import has_role


class StatusReason(TextChoices):
    SECURITY = "security", "Подозрение на компрометацию"
    RULE_VIOLATION = "rule_violation", "Нарушение правил"
    DEPARTURE = "departure", "Уход сотрудника или студента"
    USER_REQUEST = "user_request", "Запрос пользователя"
    ADMIN_DECISION = "administrative_decision", "Решение администратора"


STATUS_LABELS = {
    AccountStatus.BLOCKED: "Заблокировать",
    AccountStatus.ACTIVE: "Разблокировать",
    AccountStatus.CLOSED: "Закрыть учётную запись",
}
ALLOWED_STATUS_CHANGES = {
    AccountStatus.PENDING: (AccountStatus.CLOSED,),
    AccountStatus.ACTIVE: (AccountStatus.BLOCKED, AccountStatus.CLOSED),
    AccountStatus.BLOCKED: (AccountStatus.ACTIVE, AccountStatus.CLOSED),
}


def status_choices(status):
    return [(next_status, STATUS_LABELS[next_status]) for next_status in ALLOWED_STATUS_CHANGES.get(status, ())]


@transaction.atomic
def change_status(*, admin_id, user_id, status, reason):
    lock_university_scope()
    account = lock_account(user_id)
    if account is None:
        raise ObjectDoesNotExist
    if not can_change_account_status(admin_id, user_id, account.department_id):
        raise PermissionDenied
    previous = account.status
    if reason not in StatusReason.values:
        raise ValidationError("Выберите основание изменения статуса.")
    if status not in ALLOWED_STATUS_CHANGES.get(previous, ()):
        raise ValidationError("Текущий статус не допускает это действие.")
    if (previous == AccountStatus.ACTIVE and has_role(user_id, Role.ADMIN, None)
            and not has_other_university_admin(user_id)):
        raise ValidationError("Последний действующий администратор университета должен сохранить доступ.")
    account.status = status
    account.save(update_fields=["status"])
    now = timezone.now()
    if status != AccountStatus.ACTIVE:
        end_sessions(user_id, now)
        invalidate_email_tokens(user_id, EmailToken.Purpose.RESET, now)
    if status == AccountStatus.CLOSED:
        invalidate_email_tokens(user_id, EmailToken.Purpose.CONFIRM, now)
    if status == AccountStatus.BLOCKED and account.email:
        notify(recipient_id=user_id, kind=NotificationType.BLOCK,
               message=f"Учётная запись заблокирована. Основание: {StatusReason(reason).label}.")
    record(user_id=admin_id, action="update", entity_type="account", entity_id=user_id,
           old_value={"status": previous}, new_value={"status": status}, reason=reason)
