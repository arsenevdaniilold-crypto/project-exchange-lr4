"""Проекции учётных записей для локального справочника."""

from .models import AccountStatus, LoginLog, ProfileNameRevision, UserAccount


def users_in_departments(departments):
    return UserAccount.objects.filter(department_id__in=departments).values("pk")


def lock_active_user(user_id):
    return UserAccount.objects.select_for_update(no_key=True).filter(pk=user_id, status=AccountStatus.ACTIVE).first()


def login_history():
    return LoginLog.objects.all()


def name_change(user_id, revision_id):
    return ProfileNameRevision.objects.filter(user_id=user_id, pk=revision_id).values_list(
        "previous_name", "current_name",
    ).first()


PROFILE_FIELDS = ("id", "email", "full_name", "status", "department_id", "group_id")


def get_profile(user_id):
    profile = UserAccount.objects.filter(pk=user_id).values(*PROFILE_FIELDS).first()
    if profile and profile["status"] == AccountStatus.DELETED:
        profile.update(full_name="Удалённый пользователь", email=None, department_id=None, group_id=None)
    return profile


def find_active_profile(email):
    return UserAccount.objects.filter(email__iexact=email.strip(), status=AccountStatus.ACTIVE).values(*PROFILE_FIELDS).first()


def profiles_in_group(group_id):
    return list(
        UserAccount.objects.filter(group_id=group_id).exclude(status=AccountStatus.DELETED)
        .order_by("full_name", "id").values(*PROFILE_FIELDS),
    )


def active_profiles(user_ids):
    return list(
        UserAccount.objects.filter(pk__in=list(user_ids), status=AccountStatus.ACTIVE)
        .order_by("id").values(*PROFILE_FIELDS),
    )


def has_department_members(department_id):
    return UserAccount.objects.filter(department_id=department_id).exists()


def update_affiliations(assignments, observed_groups):
    people = UserAccount.objects.select_for_update().filter(ad_guid__isnull=False).exclude(status=AccountStatus.DELETED)
    changed = []
    for person in people.order_by("pk"):
        if person.ad_guid in assignments:
            target = assignments[person.ad_guid]
        elif person.group_id in observed_groups:
            target = (None, None)
        else:
            continue
        if target != (person.group_id, person.department_id):
            person.group_id, person.department_id = target
            changed.append(person)
    UserAccount.objects.bulk_update(changed, ["group_id", "department_id"], batch_size=500)
    return len(changed)
