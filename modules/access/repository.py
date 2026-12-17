"""Операции хранения подразделений, групп и ролей."""

from django.db.models import Exists, F, Q, Value
from django.db.models.functions import Lower

from modules.access.models import Department, DepartmentLevel, StudyGroup, UserRole


def get_department(department_id):
    return Department.objects.filter(pk=department_id).first()


def get_group(group_id):
    return StudyGroup.objects.filter(pk=group_id).first()


def find_group(ad_dn):
    return groups_matching_dns([ad_dn]).select_related("department").first()


def groups_matching_dns(group_dns):
    names = {name for name in group_dns if name}
    normalized = [Lower(Value(name)) for name in names]
    return StudyGroup.objects.alias(normalized_dn=Lower("ad_dn")).filter(normalized_dn__in=normalized)


def groups_in_departments(department_ids):
    return list(
        StudyGroup.objects.filter(department_id__in=department_ids)
        .order_by("name", "pk").values("id", "name", "department_id"),
    )


def department_tree(department_id):
    scope = Q(pk=department_id) | Q(parent_id=department_id) | Q(parent__parent_id=department_id)
    return Department.objects.filter(scope).order_by(F("parent_id").asc(nulls_first=True), "name", "id")


def assign_role(*, user, role, department=None, granted_by=None):
    if department is not None and department.level == DepartmentLevel.UNIVERSITY:
        department = None
    return UserRole.objects.create(user=user, role=role, department=department, granted_by=granted_by)


def roles_covering(department_id):
    scope = Q(department_id__isnull=True)
    if department_id is not None:
        target = Department.objects.filter(pk=department_id)
        scope |= Q(department_id__in=target.values("pk"))
        scope |= Q(department_id__in=target.values("parent_id"))
        scope |= Q(department_id__in=target.values("parent__parent_id"))
        scope &= Q(Exists(target))
    return UserRole.objects.filter(scope)
