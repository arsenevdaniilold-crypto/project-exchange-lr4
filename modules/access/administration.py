"""Проверки области управления учётными записями."""

from django.core.exceptions import PermissionDenied

from .models import Role, UserRole
from .permissions import has_role


def can_manage_accounts(user_id):
    return UserRole.objects.filter(user_id=user_id, role=Role.ADMIN).exists()


def require_account_admin(actor_id, account):
    if not has_role(actor_id, Role.ADMIN, account.department_id):
        raise PermissionDenied
