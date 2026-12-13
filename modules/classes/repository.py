"""Операции хранения классов. Оркестрация прав находится в сервисе."""

from .models import ClassMember, StudyClass


def memberships_of(user_id):
    return ClassMember.objects.filter(user_id=user_id).select_related("study_class")


def find_class(class_id, *, lock=False):
    classes = StudyClass.objects.select_for_update() if lock else StudyClass.objects
    return classes.filter(pk=class_id).first()


def create_membership(*, study_class, user_id, member_role):
    return ClassMember.objects.create(study_class=study_class, user_id=user_id, member_role=member_role)
