"""IClasses: состав классов и предметные полномочия."""

from django.core.exceptions import PermissionDenied

from modules.access import permissions
from modules.access.models import Role

from . import repository
from .models import MembershipRole


def get_classes_of(user_id):
    return repository.memberships_of(user_id).order_by("study_class__name", "study_class_id")


def is_student_of(user_id, class_id):
    return repository.memberships_of(user_id).filter(
        study_class_id=class_id, member_role=MembershipRole.STUDENT,
    ).exists()


def is_teacher_of(user_id, class_id):
    membership = repository.memberships_of(user_id).filter(
        study_class_id=class_id, member_role=MembershipRole.TEACHER,
    ).first()
    return membership is not None and permissions.has_role(
        user_id, Role.TEACHER, membership.study_class.department_id,
    )


def add_member(*, study_class, user_id, member_role):
    if member_role == MembershipRole.TEACHER and not permissions.has_role(user_id, Role.TEACHER, study_class.department_id):
        raise PermissionDenied("Для преподавателя класса требуется системная роль преподавателя.")
    return repository.create_membership(study_class=study_class, user_id=user_id, member_role=member_role)
