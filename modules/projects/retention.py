from django.db import connection

from .models import Project


def expired_ids(cutoff):
    return Project.objects.filter(archived_at__lt=cutoff).order_by("pk").values_list("pk", flat=True)


def lock_expired(project_id, cutoff):
    return Project.objects.select_for_update().filter(pk=project_id, archived_at__lt=cutoff).first()


def expire(project_id):
    with connection.cursor() as cursor:
        cursor.execute("SELECT projects.expire_project(%s)", [project_id])
        if not cursor.fetchone()[0]:
            raise ValueError("Срок хранения проекта ещё не закончился.")
