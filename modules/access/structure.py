"""Поддержка дерева подразделений университета."""

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models.deletion import ProtectedError

from modules.accounts.directory_data import has_department_members
from modules.audit.service import record

from . import repository
from .models import Department, DepartmentLevel, Role
from .permissions import has_role


CHILD_LEVEL = {DepartmentLevel.UNIVERSITY: DepartmentLevel.FACULTY, DepartmentLevel.FACULTY: DepartmentLevel.CHAIR}


def require_structure_admin(user_id):
    if not has_role(user_id, Role.ADMIN, None):
        raise PermissionDenied


def university_structure():
    root = Department.objects.get(level=DepartmentLevel.UNIVERSITY)
    return repository.department_tree(root.pk)


@transaction.atomic
def add_department(*, user_id, parent_id, name):
    require_structure_admin(user_id)
    parent = Department.objects.select_for_update().get(pk=parent_id)
    level = CHILD_LEVEL.get(parent.level)
    if level is None:
        raise ValidationError("Кафедра не может содержать другие подразделения.")
    department = Department.objects.create(parent=parent, level=level, name=name)
    record(user_id=user_id, action="create", entity_type="department", entity_id=department.pk,
           new_value={"department_id": parent.pk})
    return department


@transaction.atomic
def change_department(*, user_id, department_id, name=None):
    require_structure_admin(user_id)
    department = Department.objects.select_for_update().get(pk=department_id)
    if department.level == DepartmentLevel.UNIVERSITY:
        raise ValidationError("Корневой узел университета нельзя изменить на этой странице.")
    if name is not None:
        if department.name != name:
            department.name = name
            department.save(update_fields=["name"])
            record(user_id=user_id, action="update", entity_type="department", entity_id=department_id)
        return
    if has_department_members(department_id):
        raise ValidationError("В подразделении есть пользователи. Удаление недоступно.")
    try:
        department.delete()
    except ProtectedError:
        raise ValidationError("С подразделением связаны классы, группы, роли или кафедры. Удаление недоступно.") from None
    record(user_id=user_id, action="delete", entity_type="department", entity_id=department_id)
