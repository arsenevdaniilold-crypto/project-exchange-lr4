"""Завершение восстановления пароля под блокировкой учётной записи."""

from django.contrib.auth.hashers import make_password
from django.db import transaction
from django.utils import timezone
from django.views.decorators.debug import sensitive_variables

from modules.audit.service import record

from . import repository
from .confirmation import EMAIL_TOKEN_PATTERN
from .models import AccountStatus, EmailToken
from .passwords import validate_account_password


@sensitive_variables()
@transaction.atomic
def reset_password(token, password):
    if not EMAIL_TOKEN_PATTERN.fullmatch(token):
        return False
    candidate = repository.find_email_token(token, EmailToken.Purpose.RESET)
    if candidate is None:
        return False
    account = repository.lock_account(candidate.user_id)
    if account is None or account.status != AccountStatus.ACTIVE:
        return False
    current = repository.find_email_token(token, EmailToken.Purpose.RESET)
    now = timezone.now()
    if current is None or current.used_at is not None or current.expires_at <= now:
        return False
    validate_account_password(password)
    account.password_hash = make_password(password)
    account.save(update_fields=["password_hash"])
    repository.invalidate_email_tokens(account.pk, EmailToken.Purpose.RESET, now)
    repository.end_sessions(account.pk, now)
    record(user_id=account.pk, action="update", entity_type="account", entity_id=account.pk, reason="password_reset")
    return True
