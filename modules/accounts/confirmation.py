"""Подтверждение почты и одноразовые ссылки."""

import re

from django.db import transaction
from django.utils import timezone
from django.views.decorators.debug import sensitive_variables

from . import repository
from .models import AccountStatus, EmailToken


EMAIL_TOKEN_PATTERN = re.compile(r"[A-Za-z0-9_-]{43}")


@sensitive_variables()
@transaction.atomic
def confirm_email(token):
    if not EMAIL_TOKEN_PATTERN.fullmatch(token):
        return None
    candidate = repository.find_email_token(token, EmailToken.Purpose.CONFIRM)
    if candidate is None:
        return None
    account = repository.lock_account(candidate.user_id)
    if account is None or account.status != AccountStatus.PENDING:
        return None
    current = repository.find_email_token(token, EmailToken.Purpose.CONFIRM)
    now = timezone.now()
    if current is None or current.used_at is not None or current.expires_at <= now:
        return None
    current.used_at = now
    current.save(update_fields=["used_at"])
    account.status = AccountStatus.ACTIVE
    account.save(update_fields=["status"])
    return account.pk
