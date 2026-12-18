"""Доступ к таблицам проектов с общим фильтром активных записей."""

from django.db.models import Count, Exists, OuterRef, Q

from .models import Comment, Project, ProjectLike, ProjectRevision, ProjectStatus, Subject


def subjects():
    return Subject.objects.all()


def projects_in_departments(departments):
    return Project.objects.filter(study_class__department_id__in=departments).values("pk")


def active_projects():
    return Project.objects.filter(archived_at__isnull=True)


def published_projects():
    return active_projects().filter(status=ProjectStatus.APPROVED)


def projects_by_author(user_id):
    return active_projects().filter(author_id=user_id).annotate(
        comment_count=Count("comment", filter=Q(comment__is_grade_feedback=False), distinct=True),
        like_count=Count("projectlike__user_id", distinct=True),
        edited_by_staff=Exists(ProjectRevision.objects.filter(project_id=OuterRef("pk")).exclude(editor_id=user_id)),
    ).order_by("-created_at", "-pk")


def author_activity(user_id):
    return {
        "projects": active_projects().filter(author_id=user_id).count(),
        "comments": Comment.objects.filter(author_id=user_id, project__archived_at__isnull=True,
                                          is_grade_feedback=False).count(),
        "likes": ProjectLike.objects.filter(user_id=user_id, project__archived_at__isnull=True).count(),
    }


def published_by_subject(subject_id):
    return published_projects().filter(subject_id=subject_id).order_by("-created_at", "-pk")


def best_projects(subject_id=None):
    results = published_projects().filter(best_mark__isnull=False).select_related("subject")
    if subject_id is not None:
        results = results.filter(subject_id=subject_id)
    return results.order_by("-created_at", "-pk")


def project_like_counts(project_ids):
    rows = ProjectLike.objects.filter(project_id__in=project_ids).values("project_id").annotate(total=Count("user_id"))
    return {row["project_id"]: row["total"] for row in rows}


def pending_projects(class_ids):
    return active_projects().filter(status=ProjectStatus.PENDING, study_class_id__in=class_ids).order_by("created_at", "id")


def find_active_project(project_id, *, lock=False):
    projects = active_projects()
    if lock:
        projects = projects.select_for_update()
    return projects.filter(pk=project_id).first()


def create_project(**fields):
    return Project.objects.create(**fields)


def revisions_for_project(project_id):
    return ProjectRevision.objects.filter(project_id=project_id).order_by("-created_at", "-pk")


def project_has_file(key):
    return Project.objects.filter(file_key=key).exists()


def referenced_files(keys):
    return set(Project.objects.filter(file_key__in=keys).values_list("file_key", flat=True))


def count_uploads_between(start, end):
    return Project.objects.filter(created_at__gte=start, created_at__lt=end).count()


def project_comments(project_id):
    return Comment.objects.filter(project_id=project_id, is_grade_feedback=False).order_by("created_at", "id")


def grade_feedback_bodies(comment_ids):
    return dict(Comment.objects.filter(pk__in=comment_ids, is_grade_feedback=True).values_list("pk", "body"))


def remove_public_comment(project_id, comment_id):
    return project_comments(project_id).filter(pk=comment_id).delete()[0]
