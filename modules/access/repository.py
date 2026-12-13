"""Операции хранения подразделений, групп и ролей."""

from django.db.models import Exists, Q

from modules.access.models import Department, DepartmentLevel, StudyGroup, UserRole


def get_department(department_id):
    return Department.objects.filter(pk=department_id).first()


def find_group(ad_dn):
    return StudyGroup.objects.select_related("department").filter(ad_dn=ad_dn).first()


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
