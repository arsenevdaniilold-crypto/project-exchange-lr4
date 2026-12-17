"""Оценки, связанные с публичными комментариями."""

from django.core.exceptions import ObjectDoesNotExist, PermissionDenied, ValidationError
from django.db import transaction

from modules.audit.service import record
from modules.projects import comments, moderation_api

from . import repository
from .models import GradeKind
from .rating import recalculate_rating


@transaction.atomic
def publish_review(*, user_id, project_id, body, value):
    project = moderation_api.get_for_update(project_id)
    if project is None:
        raise ObjectDoesNotExist
    if project.author_id == user_id:
        raise ValidationError("Свой проект оценивать нельзя.")
    if type(value) is not int or not 1 <= value <= 5:
        raise ValidationError("Оценка должна быть от 1 до 5.")
    grade = repository.find_grade(project_id, user_id)
    if grade and grade.kind != GradeKind.REVIEW:
        raise ValidationError("Вы уже оценили этот проект как преподаватель.")
    previous = {"value": grade.value, "kind": grade.kind} if grade else None
    comment, can_manage = comments.publish_comment(user_id=user_id, project_id=project_id, body=body,
                                                   review_value=value)
    if grade:
        grade = repository.save_grade(grade, value=value, comment_id=comment.pk)
    else:
        grade = repository.create_grade(project_id=project_id, author_id=user_id, value=value,
                                        kind=GradeKind.REVIEW, comment_id=comment.pk)
    recalculate_rating(project_id)
    record(user_id=user_id, action="update" if previous else "create", entity_type="grade", entity_id=grade.pk,
           old_value=previous, new_value={"value": value, "kind": GradeKind.REVIEW, "project_id": project_id})
    return comment, can_manage


@transaction.atomic
def remove_public_comment(*, user_id, project_id, comment_id):
    project = moderation_api.get_for_update(project_id)
    if project is None:
        raise ObjectDoesNotExist
    if not comments.can_manage_comments(user_id, project):
        raise PermissionDenied
    grade = repository.comment_review_grade(project_id, comment_id)
    if grade:
        record(user_id=user_id, action="delete", entity_type="grade", entity_id=grade.pk,
               old_value={"value": grade.value, "kind": grade.kind, "project_id": project_id})
        grade.delete()
    comments.remove_comment(user_id=user_id, project_id=project_id, comment_id=comment_id)
    if grade is not None:
        recalculate_rating(project_id)
