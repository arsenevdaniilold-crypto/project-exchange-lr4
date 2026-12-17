"""Проверки области управления учётными записями."""

from django.core.exceptions import PermissionDenied

from modules.accounts.models import AccountStatus

from .models import Department, DepartmentLevel, Role, UserRole
from .permissions import departments_for_role, has_role
from .repository import roles_covering


def can_manage_accounts(user_id):
    return UserRole.objects.filter(user_id=user_id, role=Role.ADMIN, user__status=AccountStatus.ACTIVE).exists()


def _can_manage_department_accounts(actor_id, department_id):
    return roles_covering(department_id).filter(user_id=actor_id, role=Role.ADMIN,
                                                user__status=AccountStatus.ACTIVE).exists()


def require_account_admin(actor_id, account):
    if not _can_manage_department_accounts(actor_id, account.department_id):
        raise PermissionDenied


def lock_university_scope():
    return Department.objects.select_for_update().get(level=DepartmentLevel.UNIVERSITY)


def has_other_university_admin(user_id):
    admins = UserRole.objects.filter(role=Role.ADMIN, department__isnull=True, user__status=AccountStatus.ACTIVE)
    return admins.exclude(user_id=user_id).exists()


def can_change_account_status(actor_id, user_id, department_id):
    if not _can_manage_department_accounts(actor_id, department_id):
        return False
    if has_role(actor_id, Role.ADMIN, None):
        return True
    department_ids = [entry["id"] for entry in departments_for_role(actor_id, Role.ADMIN)]
    return not UserRole.objects.filter(user_id=user_id, role=Role.ADMIN).exclude(department_id__in=department_ids).exists()
