"""Выдача и снятие ролей администраторами."""

from django.core.exceptions import ObjectDoesNotExist, PermissionDenied, ValidationError
from django.db import transaction

from modules.accounts.models import AccountStatus
from modules.accounts.admin_api import lock_account
from modules.audit.service import record, require_latest

from .administration import has_other_university_admin, lock_university_scope, require_account_admin
from .models import Role, UserRole
from .permissions import has_role


def visible_roles(admin_id, user_id, departments):
    rows = UserRole.objects.filter(user_id=user_id).select_related("department").order_by("role", "department_id")
    if has_role(admin_id, Role.ADMIN, None):
        return rows
    return rows.filter(department_id__in=[department["id"] for department in departments])


def _editable_account(admin_id, user_id):
    account = lock_account(user_id)
    if account is None:
        raise ObjectDoesNotExist
    require_account_admin(admin_id, account)
    return account


@transaction.atomic
def grant(*, admin_id, user_id, role, department_id):
    root = lock_university_scope()
    scope_id = None if department_id == root.pk else department_id
    if not has_role(admin_id, Role.ADMIN, scope_id):
        raise PermissionDenied
    account = _editable_account(admin_id, user_id)
    if account.status != AccountStatus.ACTIVE:
        raise ValidationError("Выдавать новые роли можно только действующим учётным записям.")
    if role not in Role.values:
        raise ValidationError("Выберите роль из списка.")
    if UserRole.objects.filter(user_id=user_id, role=role, department_id=scope_id).exists():
        return
    assignment = UserRole.objects.create(user_id=user_id, role=role, department_id=scope_id, granted_by_id=admin_id)
    record(user_id=admin_id, action="create", entity_type="role", entity_id=assignment.pk,
           new_value={"user_id": user_id, "role": role, "department_id": scope_id})


@transaction.atomic
def revoke(*, admin_id, user_id, assignment_id):
    lock_university_scope()
    account = _editable_account(admin_id, user_id)
    assignment = UserRole.objects.get(pk=assignment_id, user_id=user_id)
    if not has_role(admin_id, Role.ADMIN, assignment.department_id):
        raise PermissionDenied
    if (assignment.role == Role.ADMIN and assignment.department_id is None and account.status == AccountStatus.ACTIVE
            and not has_other_university_admin(user_id)):
        raise ValidationError("Нельзя снять роль у последнего действующего администратора университета.")
    previous = {"user_id": user_id, "role": assignment.role, "department_id": assignment.department_id}
    assignment.delete()
    record(user_id=admin_id, action="delete", entity_type="role", entity_id=assignment_id, old_value=previous)


@transaction.atomic
def restore_role(admin_id, entry):
    root = lock_university_scope()
    require_latest(entry)
    state = entry.old_value or entry.new_value
    if entry.action == "create":
        revoke(admin_id=admin_id, user_id=state["user_id"], assignment_id=entry.entity_id)
    else:
        grant(admin_id=admin_id, user_id=state["user_id"], role=state["role"],
              department_id=state["department_id"] or root.pk)
    record(user_id=admin_id, action="rollback", entity_type="role", entity_id=entry.entity_id,
           old_value=entry.new_value, new_value={**(entry.old_value or {}), "source_log_id": entry.pk})
