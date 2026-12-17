"""Изменение собственных данных и запись истории имени."""

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.views.decorators.debug import sensitive_variables

from modules.audit.service import record

from .models import AccountStatus, ProfileNameRevision
from .repository import lock_account


@sensitive_variables()
@transaction.atomic
def change_name(user_id, full_name):
    account = lock_account(user_id)
    if account is None or account.status != AccountStatus.ACTIVE:
        raise PermissionDenied
    full_name = full_name.strip()
    if not full_name or len(full_name) > 180:
        raise ValidationError("Введите имя длиной от 1 до 180 символов.")
    if account.full_name == full_name:
        return
    revision = ProfileNameRevision.objects.create(user=account, previous_name=account.full_name,
                                                   current_name=full_name)
    record(user_id=account.pk, action="update", entity_type="account", entity_id=account.pk,
           new_value={"profile_name_revision_id": revision.pk})
    account.full_name = full_name
    account.save(update_fields=["full_name"])
