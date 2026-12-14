"""Доступ к таблицам проектов с общим фильтром активных записей."""

from .models import Comment, Project, ProjectStatus, Subject


def subjects():
    return Subject.objects.all()


def active_projects():
    return Project.objects.filter(archived_at__isnull=True)


def published_projects():
    return active_projects().filter(status=ProjectStatus.APPROVED)


def pending_projects(class_ids):
    return active_projects().filter(status=ProjectStatus.PENDING, study_class_id__in=class_ids).order_by("created_at", "id")


def find_active_project(project_id, *, lock=False):
    projects = active_projects()
    if lock:
        projects = projects.select_for_update()
    return projects.filter(pk=project_id).first()


def create_project(**fields):
    return Project.objects.create(**fields)


def project_has_file(key):
    return Project.objects.filter(file_key=key).exists()


def count_uploads_between(start, end):
    return Project.objects.filter(created_at__gte=start, created_at__lt=end).count()


def project_comments(project_id):
    return Comment.objects.filter(project_id=project_id).order_by("created_at", "id")
