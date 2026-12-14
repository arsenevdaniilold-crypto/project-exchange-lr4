"""IClasses: состав классов и предметные полномочия."""

from django.core.exceptions import ObjectDoesNotExist, PermissionDenied
from django.db import transaction

from modules.access import permissions
from modules.access.models import Role

from . import repository
from .models import MembershipRole


def get_classes_of(user_id):
    return repository.memberships_of(user_id).order_by("study_class__name", "study_class_id")


def get_class(class_id):
    return repository.find_class(class_id)


def get_class_ids_in(department_ids):
    return repository.class_ids_in(department_ids)


def get_teacher_ids(class_id):
    return [user_id for user_id in repository.teacher_ids(class_id) if is_teacher_of(user_id, class_id)]


def is_student_of(user_id, class_id):
    return repository.memberships_of(user_id).filter(
        study_class_id=class_id, member_role=MembershipRole.STUDENT,
    ).exists()


def find_class_for_student(user_id, class_id, *, lock=False):
    classroom = repository.find_class(class_id, lock=lock)
    if classroom is not None and is_student_of(user_id, class_id):
        return classroom
    return None


def is_teacher_of(user_id, class_id):
    membership = repository.memberships_of(user_id).filter(
        study_class_id=class_id, member_role=MembershipRole.TEACHER,
    ).first()
    return membership is not None and permissions.has_role(
        user_id, Role.TEACHER, membership.study_class.department_id,
    )


@transaction.atomic
def add_member(*, class_id, user_id, member_role):
    study_class = repository.find_class(class_id, lock=True)
    if study_class is None:
        raise ObjectDoesNotExist("Класс не найден.")
    if member_role == MembershipRole.TEACHER and not permissions.has_role(user_id, Role.TEACHER, study_class.department_id):
        raise PermissionDenied("Для преподавателя класса требуется системная роль преподавателя.")
    return repository.create_membership(study_class=study_class, user_id=user_id, member_role=member_role)
