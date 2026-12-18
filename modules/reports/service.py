from datetime import date, datetime, time, timedelta

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection, transaction
from django.utils import timezone

from modules.access.models import Department, Role
from modules.access.permissions import can_see_report, departments_for_role
from modules.access.users import get_department_tree
from modules.audit.models import AuditLog
from modules.moderation.models import Grade
from modules.projects.models import Comment, Project, ProjectLike

from .models import ActivityReport


def report_departments(user_id):
    return {entry["id"]: entry["name"] for role in (Role.ADMIN, Role.MANAGER)
            for entry in departments_for_role(user_id, role)}


def _counts(department_id, start, end):
    if start > end or end == date.max or start == date.min:
        raise ValidationError("Проверьте начало и конец периода.")
    window = {
        "created_at__gte": timezone.make_aware(datetime.combine(start, time.min)),
        "created_at__lt": timezone.make_aware(datetime.combine(end + timedelta(days=1), time.min)),
    }
    departments = [entry["id"] for entry in get_department_tree(department_id)]
    projects = Project.objects.filter(study_class__department_id__in=departments).values("pk")
    events = AuditLog.objects.filter(entity_type="project", entity_id__in=projects,
                                     action__in=["update", "withdraw"],
                                     new_value__status__in=["approved", "rejected", "withdrawn"],
                                     new_value__has_key="moderator_id", **window)
    return {
        "projects": projects.filter(**window).count(),
        "comments": Comment.objects.filter(project_id__in=projects, is_grade_feedback=False, **window).count(),
        "likes": ProjectLike.objects.filter(project_id__in=projects, **window).count(),
        "grades": Grade.objects.filter(project_id__in=projects, **window).count(),
        "decisions": events.count(),
    }


def _generate(department_id, start, end, kind):
    nested = connection.in_atomic_block
    with transaction.atomic():
        if not nested:
            with connection.cursor() as cursor:
                cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        return ActivityReport.objects.create(department_id=department_id, start=start, end=end,
                                             kind=kind, **_counts(department_id, start, end))


def generate_manual(user_id, department_id, start, end):
    if not can_see_report(user_id, department_id):
        raise PermissionDenied
    return _generate(department_id, start, end, ActivityReport.Kind.MANUAL)


def scheduled_reports(today=None):
    today = today or timezone.localdate()
    periods = []
    yesterday = today - timedelta(days=1)
    if today.weekday() == 0:
        periods.append((today - timedelta(days=7), ActivityReport.Kind.WEEK))
    if today.day == 1:
        periods.append((yesterday.replace(day=1), ActivityReport.Kind.MONTH))
    for start, kind in periods:
        completed = ActivityReport.objects.filter(start=start, end=yesterday, kind=kind).values("department_id")
        for department_id in Department.objects.exclude(pk__in=completed).values_list("pk", flat=True):
            _generate(department_id, start, yesterday, kind)
