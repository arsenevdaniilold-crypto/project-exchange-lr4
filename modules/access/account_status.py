"""Административные изменения состояния учётной записи."""

from django.core.exceptions import ObjectDoesNotExist, PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import TextChoices
from django.utils import timezone

from modules.accounts.models import AccountStatus, EmailToken
from modules.accounts.admin_api import anonymize, end_sessions, invalidate_email_tokens, lock_account
from modules.audit.service import record
from modules.notifications.models import NotificationType
from modules.notifications.service import erase_recipient_mail, notify
from modules.projects import moderation_api
from .users import get_users_with_role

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


def replacements(admin_id, user_id):
    departments = moderation_api.assigned_departments(user_id)
    if not departments:
        return None
    available = None
    for department_id in departments:
        if not has_role(admin_id, Role.ADMIN, department_id):
            raise PermissionDenied
        people = {person["id"]: person for person in get_users_with_role(Role.MODERATOR, department_id)
                  if person["id"] != user_id and has_role(admin_id, Role.ADMIN, person["department_id"])}
        available = people if available is None else {key: people[key] for key in available if key in people}
    return [(key, person["full_name"] or f"Пользователь №{key}") for key, person in available.items()]


def _transfer(admin_id, user_id, replacement_id):
    choices = replacements(admin_id, user_id)
    if choices is None:
        return 0
    if replacement_id not in dict(choices):
        raise ValidationError("Выберите действующего модератора для всех подразделений проектов.")
    return moderation_api.reassign_moderator(user_id, replacement_id)


@transaction.atomic
def change_status(*, admin_id, user_id, status, reason, replacement_id=None):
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
    transferred = _transfer(admin_id, user_id, replacement_id) if status == AccountStatus.CLOSED else 0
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
    before, after = {"status": previous}, {"status": status}
    if transferred:
        before.update(moderator_id=user_id)
        after.update(moderator_id=replacement_id, project_count=transferred)
    record(user_id=admin_id, action="update", entity_type="account", entity_id=user_id,
           old_value=before, new_value=after, reason=reason)


@transaction.atomic
def delete_account(admin_id, user_id):
    lock_university_scope()
    account = lock_account(user_id)
    if account is None:
        raise ObjectDoesNotExist
    if not can_change_account_status(admin_id, user_id, account.department_id):
        raise PermissionDenied
    if account.status != AccountStatus.CLOSED:
        raise ValidationError("Перед удалением закройте учётную запись и передайте её проекты.")
    if moderation_api.assigned_departments(user_id):
        raise ValidationError("Сначала передайте проекты другому модератору.")
    erase_recipient_mail(user_id, account.email)
    account.assigned_roles.all().delete()
    anonymize(account, timezone.now())
    record(user_id=admin_id, action="delete", entity_type="account", entity_id=user_id,
           old_value={"status": "closed"}, new_value={"status": "deleted"})
