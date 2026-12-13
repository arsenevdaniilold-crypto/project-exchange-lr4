"""IUsers: локальное чтение сведений о людях и подразделениях."""

from django.db.models import F, Q
from django.db.models.functions import Lower

from modules.accounts import directory_data

from .models import Department, StudyGroup
from .repository import roles_covering


def get_user(user_id):
    return directory_data.get_profile(user_id)


def find_active_user(email):
    return directory_data.find_active_profile(email)


def get_group_members(group_id):
    if group_id is None:
        return []
    return directory_data.profiles_in_group(group_id)


def find_group_and_department(group_dns):
    names = {name.strip().lower() for name in group_dns if name.strip()}
    matches = StudyGroup.objects.alias(normalized_dn=Lower("ad_dn")).filter(normalized_dn__in=names)
    records = list(matches.values("id", "name", "department_id")[:2])
    return records[0] if len(records) == 1 else None


def get_department_tree(department_id):
    if department_id is None:
        return []
    scope = Q(pk=department_id) | Q(parent_id=department_id) | Q(parent__parent_id=department_id)
    return list(
        Department.objects.filter(scope)
        .order_by(F("parent_id").asc(nulls_first=True), "name", "id")
        .values("id", "name", "level", "parent_id"),
    )


def get_users_with_role(role, department_id):
    user_ids = roles_covering(department_id).filter(role=role).values_list("user_id", flat=True).distinct()
    return directory_data.active_profiles(user_ids)
