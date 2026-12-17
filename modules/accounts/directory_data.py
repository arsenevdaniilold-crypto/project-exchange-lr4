"""Проекции учётных записей для локального справочника."""

from .models import AccountStatus, UserAccount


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
