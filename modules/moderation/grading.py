"""Выставление оценки и выдача закрытого отзыва участникам."""

from collections import defaultdict
from decimal import Decimal, ROUND_HALF_UP

from django.core.exceptions import ObjectDoesNotExist, PermissionDenied, ValidationError
from django.db import transaction

from modules.access import users
from modules.audit.service import record, require_latest
from modules.access.permissions import has_role
from modules.access.models import Role
from modules.classes import service as classes
from modules.notifications.models import NotificationType
from modules.notifications.service import notify
from modules.projects import moderation_api, queries as projects
from modules.projects.models import ProjectStatus

from . import repository
from .models import GradeKind
from .rating import recalculate_rating


@transaction.atomic
def restore_grade(admin_id, entry):
    project = moderation_api.get_for_update(entry.new_value["project_id"])
    if project is None:
        raise ObjectDoesNotExist
    classroom = classes.get_class(project.study_class_id)
    if not has_role(admin_id, Role.ADMIN, classroom.department_id):
        raise PermissionDenied
    require_latest(entry)
    grade = repository.grades_for(project.pk).select_for_update().get(pk=entry.entity_id)
    if grade.value != entry.new_value["value"] or grade.kind != entry.old_value["kind"]:
        raise ValidationError("Оценка уже изменилась.")
    repository.save_grade(grade, value=entry.old_value["value"], comment_id=grade.comment_id)
    recalculate_rating(project.pk)
    record(user_id=admin_id, action="rollback", entity_type="grade", entity_id=grade.pk,
           old_value=entry.new_value, new_value={**entry.old_value, "project_id": project.pk, "source_log_id": entry.pk})


def can_grade(teacher_id, project):
    return (
        project.archived_at is None and project.status == ProjectStatus.APPROVED
        and classes.is_teacher_of(teacher_id, project.study_class_id)
    )


def visible_rating(user_id, project):
    if project.rating is None or project.author_id == user_id:
        return project.rating
    if classes.is_teacher_of(user_id, project.study_class_id):
        return project.rating
    average = repository.average_grade(project.pk, minimum_count=2)
    if average is None:
        return None
    return average.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def public_ratings(project_ids):
    return {
        project_id: average.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        for project_id, average in repository.public_averages(project_ids).items()
    }


def _require_grader(project, teacher_id):
    if project is None:
        raise ObjectDoesNotExist
    if not classes.is_teacher_of(teacher_id, project.study_class_id):
        raise PermissionDenied
    if project.status != ProjectStatus.APPROVED:
        raise ValidationError("Оценить можно только одобренный проект.")
    return project


def gradeable_project(project_id, teacher_id):
    return _require_grader(projects.find_active_project(project_id), teacher_id)


def _present_grades(grades):
    feedback = projects.grade_feedback_bodies([grade.comment_id for grade in grades if grade.comment_id])
    return [{"project_id": grade.project_id, "value": grade.value, "kind": grade.get_kind_display(),
             "feedback": feedback.get(grade.comment_id, "")} for grade in grades]


def received_grades(author_id, project_ids):
    authorized = projects.authored_project_ids(author_id, project_ids)
    result = defaultdict(list)
    for grade in _present_grades(list(repository.grades_for_projects(authorized))):
        result[grade["project_id"]].append(grade)
    return result


def draft_grade(teacher_id, project_id):
    grade = repository.find_grade(project_id, teacher_id)
    if grade is None or grade.kind != GradeKind.TEACHER:
        return {}
    return _present_grades([grade])[0]


@transaction.atomic
def grade_project(*, teacher_id, project_id, value, feedback):
    project = _require_grader(moderation_api.get_for_update(project_id), teacher_id)
    if type(value) is not int or value < 1 or value > 5:
        raise ValidationError("Оценка должна быть от 1 до 5.")
    grade = repository.find_grade(project_id, teacher_id)
    if grade and grade.kind != GradeKind.TEACHER:
        raise ValidationError("Для этого проекта у вас уже есть оценка в отзыве.")
    previous = {"value": grade.value, "kind": grade.kind} if grade else None
    if grade and grade.comment_id:
        moderation_api.update_grade_feedback(
            project_id=project_id, author_id=teacher_id, comment_id=grade.comment_id, body=feedback,
        )
        comment_id = grade.comment_id
    else:
        comment_id = moderation_api.add_comment(project_id, teacher_id, feedback, is_grade_feedback=True).pk

    if grade:
        grade = repository.save_grade(grade, value=value, comment_id=comment_id)
    else:
        grade = repository.create_grade(
            project_id=project_id, author_id=teacher_id, value=value, kind=GradeKind.TEACHER, comment_id=comment_id,
        )
    recalculate_rating(project_id)
    author = users.get_user(project.author_id)
    if author and author["email"]:
        notify(recipient_id=author["id"], kind=NotificationType.GRADE, project_id=project_id,
               message=f"Проект «{project.title}» получил оценку {value} из 5.")
    record(
        user_id=teacher_id, action="update" if previous else "create", entity_type="grade", entity_id=grade.pk,
        old_value=previous, new_value={"value": value, "kind": GradeKind.TEACHER, "project_id": project_id},
    )
