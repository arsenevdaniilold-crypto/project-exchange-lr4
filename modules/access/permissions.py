"""Проверки области действия системных ролей."""

from django.db.models import Exists, OuterRef, Q

from .models import Department, Role, UserRole
from .repository import roles_covering


def has_role(user_id, role, department_id):
    return roles_covering(department_id).filter(user_id=user_id, role=role).exists()


def is_moderator(user_id, department_id):
    """Проверить полномочие модерации по ДП-04."""
    return roles_covering(department_id).filter(user_id=user_id, role__in=(Role.MODERATOR, Role.ADMIN)).exists()


def can_see_report(user_id, department_id):
    return roles_covering(department_id).filter(user_id=user_id, role__in=(Role.ADMIN, Role.MANAGER)).exists()


def can_see_personal_data(user_id, department_id, *, teaches_student=False):
    eligible_roles = (Role.ADMIN, Role.TEACHER) if teaches_student else (Role.ADMIN,)
    return roles_covering(department_id).filter(user_id=user_id, role__in=eligible_roles).exists()


def departments_for_role(user_id, role):
    grants = UserRole.objects.filter(user_id=user_id, role=role).filter(
        Q(department_id__isnull=True)
        | Q(department_id=OuterRef("pk"))
        | Q(department_id=OuterRef("parent_id"))
        | Q(department_id=OuterRef("parent__parent_id")),
    )
    return list(Department.objects.filter(Exists(grants)).order_by("name", "pk").values("id", "name"))
