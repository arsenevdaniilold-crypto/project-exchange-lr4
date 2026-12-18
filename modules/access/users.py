"""IUsers: локальное чтение сведений о людях и подразделениях."""

from modules.accounts import directory_data

from . import repository


def get_user(user_id):
    return directory_data.get_profile(user_id)


def profile_affiliation(group_id, department_id):
    group = repository.get_group(group_id) if group_id else None
    department = repository.get_department(department_id) if department_id else None
    return {"group": group.name if group else "", "department": department.name if department else ""}


def find_active_user(email):
    return directory_data.find_active_profile(email)


def get_group_members(group_id):
    if group_id is None:
        return []
    return directory_data.profiles_in_group(group_id)


def get_active_users(user_ids):
    return directory_data.active_profiles(user_ids)


def get_groups_in_departments(department_ids):
    return repository.groups_in_departments(department_ids)


def find_group_and_department(group_dns):
    matches = repository.groups_matching_dns(group_dns)
    records = list(matches.values("id", "name", "department_id")[:2])
    return records[0] if len(records) == 1 else None


def get_department_tree(department_id):
    if department_id is None:
        return []
    return list(repository.department_tree(department_id).values("id", "name", "level", "parent_id"))


def lock_active_user(user_id):
    return directory_data.lock_active_user(user_id)


def get_users_with_role(role, department_id):
    user_ids = repository.roles_covering(department_id).filter(role=role).values_list("user_id", flat=True).distinct()
    return directory_data.active_profiles(user_ids)
