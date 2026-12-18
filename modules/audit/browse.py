"""Доступ к журналам в рамках подразделений администратора."""

from django.core.exceptions import PermissionDenied
from django.db.models import BigIntegerField, Q
from django.db.models.fields.json import KT
from django.db.models.functions import Cast, Coalesce

from modules.access.models import Role
from modules.access.permissions import departments_for_role, has_role
from modules.accounts import directory_data
from modules.classes.service import get_class_ids_in
from modules.projects import queries as projects

from .models import AuditLog, ErrorLog


def journal(user_id, kind):
    departments = [row["id"] for row in departments_for_role(user_id, Role.ADMIN)]
    if not departments:
        raise PermissionDenied
    if kind == "logins":
        rows = directory_data.login_history()
    elif kind == "errors":
        rows = ErrorLog.objects.all()
    else:
        rows = AuditLog.objects.all()
    if not has_role(user_id, Role.ADMIN, None):
        people = directory_data.users_in_departments(departments)
        rows = rows.filter(user_id__in=people)
        if kind == "actions":
            class_ids = get_class_ids_in(departments)
            project_ids = projects.projects_in_departments(departments)
            rows = rows.alias(
                related_project=Cast(Coalesce(KT("new_value__project_id"), KT("old_value__project_id")),
                                     BigIntegerField()),
            ).filter(
                ~Q(entity_type="account") | Q(entity_id__in=people),
                ~Q(entity_type="department") | Q(entity_id__in=departments),
                ~Q(entity_type__in=["class", "class_member"]) | Q(entity_id__in=class_ids),
                ~Q(entity_type="class_material") | Q(new_value__class_id__in=class_ids)
                | Q(old_value__class_id__in=class_ids),
                ~Q(entity_type="project") | Q(entity_id__in=project_ids),
                ~Q(entity_type__in=["grade", "comment"]) | Q(related_project__in=project_ids),
                ~Q(entity_type="role") | Q(new_value__department_id__in=departments)
                | Q(old_value__department_id__in=departments),
            ).exclude(entity_type__in=["system_setting", "subject"])
    return rows.order_by("-pk")


def snapshot_pair(row):
    before, after = row.old_value or {}, row.new_value or {}
    if row.entity_type == "account" and "profile_name_revision_id" in after:
        names = directory_data.name_change(row.entity_id, after["profile_name_revision_id"])
        if names:
            return {"Имя": names[0]}, {"Имя": names[1]}
    if row.entity_type == "project" and "revision_id" in after:
        revision = projects.revisions_for_project(row.entity_id).filter(pk=after["revision_id"]).first()
        if revision:
            return revision.previous_values, revision.current_values
    return before, after
