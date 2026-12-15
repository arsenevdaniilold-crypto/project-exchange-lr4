"""Подтверждение почты и одноразовые ссылки."""

import re

from django.db import transaction
from django.utils import timezone
from django.views.decorators.debug import sensitive_variables

from modules.audit.service import record

from . import repository
from .models import AccountStatus


CONFIRMATION_TOKEN_PATTERN = re.compile(r"[A-Za-z0-9_-]{43}")


@sensitive_variables()
@transaction.atomic
def confirm_email(token):
    if not CONFIRMATION_TOKEN_PATTERN.fullmatch(token):
        return False
    candidate = repository.find_confirmation_token(token)
    if candidate is None:
        return False
    account = repository.lock_account(candidate.user_id)
    if account is None or account.status != AccountStatus.PENDING:
        return False
    current = repository.find_confirmation_token(token)
    now = timezone.now()
    if current is None or current.used_at is not None or current.expires_at <= now:
        return False
    current.used_at = now
    current.save(update_fields=["used_at"])
    account.status = AccountStatus.ACTIVE
    account.save(update_fields=["status"])
    record(user_id=account.pk, action="update", entity_type="account", entity_id=account.pk,
           old_value={"status": "pending"}, new_value={"status": "active"})
    return True
