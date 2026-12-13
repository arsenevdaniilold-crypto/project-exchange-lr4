"""Операции хранения подразделений, групп и ролей."""

from modules.access.models import Department, DepartmentLevel, StudyGroup, UserRole


def get_department(department_id):
    return Department.objects.filter(pk=department_id).first()


def find_group(ad_dn):
    return StudyGroup.objects.select_related("department").filter(ad_dn=ad_dn).first()


def assign_role(*, user, role, department=None, granted_by=None):
    if department is not None and department.level == DepartmentLevel.UNIVERSITY:
        department = None
    return UserRole.objects.create(user=user, role=role, department=department, granted_by=granted_by)
