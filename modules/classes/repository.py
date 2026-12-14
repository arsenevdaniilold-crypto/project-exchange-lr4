"""Операции хранения классов. Оркестрация прав находится в сервисе."""

from .models import ClassMember, StudyClass


def memberships_of(user_id):
    return ClassMember.objects.filter(user_id=user_id).select_related("study_class")


def find_class(class_id, *, lock=False):
    classes = StudyClass.objects.select_for_update() if lock else StudyClass.objects
    return classes.filter(pk=class_id).first()


def create_membership(*, study_class, user_id, member_role):
    return ClassMember.objects.create(study_class=study_class, user_id=user_id, member_role=member_role)


def create_class_record(*, teacher_id, department_id, name):
    return StudyClass.objects.create(created_by_id=teacher_id, department_id=department_id, name=name)


def student_ids(class_id):
    return ClassMember.objects.filter(study_class_id=class_id, member_role="student").values_list("user_id", flat=True)


def class_ids_in(department_ids):
    return list(StudyClass.objects.filter(department_id__in=department_ids).values_list("id", flat=True))


def teacher_ids(class_id):
    return ClassMember.objects.filter(study_class_id=class_id, member_role="teacher").values_list("user_id", flat=True)


def enroll_student(*, study_class, user_id):
    return ClassMember.objects.get_or_create(
        study_class=study_class, user_id=user_id, defaults={"member_role": "student"},
    )[1]


def remove_student(*, study_class, student_id):
    return ClassMember.objects.filter(study_class=study_class, user_id=student_id, member_role="student").delete()[0]
