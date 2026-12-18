"""Чтение проектов для модерации и журнала."""

from .repository import (
    active_projects, find_active_project, grade_feedback_bodies, pending_projects, projects_in_departments,
    revisions_for_project,
)


def authored_project_ids(author_id, ids):
    return list(active_projects().filter(pk__in=ids, author_id=author_id).values_list("pk", flat=True))


__all__ = ["authored_project_ids", "find_active_project", "grade_feedback_bodies", "pending_projects",
           "projects_in_departments", "revisions_for_project"]
