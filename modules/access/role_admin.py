"""Выдача и снятие ролей администраторами."""

from django.core.exceptions import ObjectDoesNotExist, PermissionDenied, ValidationError
from django.db import transaction

from modules.accounts.models import AccountStatus
from modules.accounts.repository import lock_account
from modules.audit.service import record

from .administration import require_account_admin
from .models import Department, DepartmentLevel, Role, UserRole
from .permissions import has_role


def visible_roles(admin_id, user_id, departments):
    rows = UserRole.objects.filter(user_id=user_id).select_related("department").order_by("role", "department_id")
    if has_role(admin_id, Role.ADMIN, None):
        return rows
    return rows.filter(department_id__in=[department["id"] for department in departments])


def _lock_admin_scope():
    return Department.objects.select_for_update().get(level=DepartmentLevel.UNIVERSITY)


def _editable_account(admin_id, user_id):
    account = lock_account(user_id)
    if account is None:
        raise ObjectDoesNotExist
    require_account_admin(admin_id, account)
    return account


@transaction.atomic
def grant(*, admin_id, user_id, role, department_id):
    root = _lock_admin_scope()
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
    _lock_admin_scope()
    account = _editable_account(admin_id, user_id)
    assignment = UserRole.objects.get(pk=assignment_id, user_id=user_id)
    if not has_role(admin_id, Role.ADMIN, assignment.department_id):
        raise PermissionDenied
    if (assignment.role == Role.ADMIN and assignment.department_id is None and account.status == AccountStatus.ACTIVE
            and not UserRole.objects.filter(role=Role.ADMIN, department__isnull=True, user__status=AccountStatus.ACTIVE)
            .exclude(pk=assignment.pk).exists()):
        raise ValidationError("Нельзя снять роль у последнего действующего администратора университета.")
    previous = {"user_id": user_id, "role": assignment.role, "department_id": assignment.department_id}
    assignment.delete()
    record(user_id=admin_id, action="delete", entity_type="role", entity_id=assignment_id, old_value=previous)
