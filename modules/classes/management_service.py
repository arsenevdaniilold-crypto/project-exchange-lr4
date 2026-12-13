"""Операции преподавателя по ведению учебного класса."""

from django.core.exceptions import ObjectDoesNotExist, PermissionDenied, ValidationError
from django.db import transaction

from modules.access import permissions, users
from modules.access.models import Role
from modules.audit.service import record

from . import repository
from .models import MembershipRole
from .service import add_member, is_teacher_of


@transaction.atomic
def create_class(*, teacher_id, department_id, name):
    if not permissions.has_role(teacher_id, Role.TEACHER, department_id):
        raise PermissionDenied
    classroom = repository.create_class_record(teacher_id=teacher_id, department_id=department_id, name=name)
    add_member(class_id=classroom.pk, user_id=teacher_id, member_role=MembershipRole.TEACHER)
    record(user_id=teacher_id, action="create", entity_type="class", entity_id=classroom.pk,
           new_value={"department_id": classroom.department_id})
    return classroom


def classroom_department_ids(classroom):
    return {entry["id"] for entry in users.get_department_tree(classroom.department_id)}


def _lock_for_teacher(teacher_id, class_id):
    classroom = repository.find_class(class_id, lock=True)
    if classroom is None:
        raise ObjectDoesNotExist
    if not is_teacher_of(teacher_id, class_id):
        raise PermissionDenied
    return classroom


def _enroll(classroom, teacher_id, profiles):
    count = 0
    for student in profiles:
        if repository.enroll_student(study_class=classroom, user_id=student["id"]):
            record(user_id=teacher_id, action="create", entity_type="class_member", entity_id=classroom.pk,
                   new_value={"student_id": student["id"], "role": MembershipRole.STUDENT})
            count += 1
    return count


@transaction.atomic
def enroll_by_email(*, teacher_id, class_id, email):
    classroom = _lock_for_teacher(teacher_id, class_id)
    profile = users.find_active_user(email)
    department_ids = classroom_department_ids(classroom)
    if profile is None or profile["department_id"] not in department_ids:
        raise ValidationError("Активный студент этого подразделения не найден.")
    group_ids = {group["id"] for group in users.get_groups_in_departments([profile["department_id"]])}
    if profile["group_id"] not in group_ids:
        raise ValidationError("Активный студент этого подразделения не найден.")
    return _enroll(classroom, teacher_id, [profile])


@transaction.atomic
def enroll_group(*, teacher_id, class_id, group_id):
    classroom = _lock_for_teacher(teacher_id, class_id)
    department_ids = classroom_department_ids(classroom)
    departments_by_group = {group["id"]: group["department_id"] for group in users.get_groups_in_departments(department_ids)}
    group_department_id = departments_by_group.get(group_id)
    if group_department_id is None:
        raise ValidationError("Учебная группа этого подразделения не найдена.")
    students = [profile for profile in users.get_group_members(group_id)
                if profile["status"] == "active" and profile["department_id"] == group_department_id]
    return _enroll(classroom, teacher_id, students)


@transaction.atomic
def remove_student(*, teacher_id, class_id, student_id):
    classroom = _lock_for_teacher(teacher_id, class_id)
    if repository.remove_student(study_class=classroom, student_id=student_id):
        record(user_id=teacher_id, action="delete", entity_type="class_member", entity_id=classroom.pk,
               old_value={"student_id": student_id, "role": MembershipRole.STUDENT})
