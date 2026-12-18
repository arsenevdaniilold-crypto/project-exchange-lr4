"""Суточная сверка локальных групп с полным снимком каталога."""

from django.db import transaction

from integrations.directory.ldap import DirectoryUnavailable, directory_from_environment
from modules.accounts.directory_data import update_affiliations
from modules.audit.errors import OperationError, report_error
from modules.audit.service import record

from .models import Department, DepartmentLevel, StudyGroup


def _read(result):
    if result.unavailable or result.value is None:
        raise DirectoryUnavailable
    return result.value


def sync_groups():
    try:
        directory = directory_from_environment()
        snapshot = [(group, _read(directory.get_group_members(group.dn))) for group in _read(directory.list_groups())]
        return _apply(snapshot)
    except DirectoryUnavailable:
        report_error(OperationError.DIRECTORY_SYNC_FAILED)
        raise


@transaction.atomic
def _apply(snapshot):
    root = Department.objects.select_for_update().get(level=DepartmentLevel.UNIVERSITY)
    assignments = {}
    observed = set()
    for group, members in snapshot:
        local = StudyGroup.objects.select_for_update().filter(ad_dn__iexact=group.dn).first()
        names = {member.department.strip().casefold() for member in members if member.department.strip()}
        if len(names) > 1:
            raise DirectoryUnavailable
        department = None
        if names:
            matches = list(Department.objects.filter(name__iexact=names.pop(), level=DepartmentLevel.CHAIR)[:2])
            if len(matches) == 1:
                department = matches[0]
        if local is None:
            if department is None:
                # Без сопоставления кафедры нельзя создавать учебную группу из произвольной группы AD.
                continue
            local = StudyGroup.objects.create(name=group.name, ad_dn=group.dn, department=department)
        elif local.name != group.name or (department and department.pk != local.department_id):
            local.name = group.name
            if department:
                local.department = department
            local.save(update_fields=["name", "department"])
        observed.add(local.pk)
        for member in members:
            if member.guid in assignments and assignments[member.guid][0] != local.pk:
                raise DirectoryUnavailable
            assignments[member.guid] = (local.pk, local.department_id)
    changed = update_affiliations(assignments, observed)
    record(user_id=None, action="update", entity_type="directory_sync", entity_id=root.pk,
           new_value={"group_count": len(observed), "account_count": changed})
    return changed
