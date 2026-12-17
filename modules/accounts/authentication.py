"""Прикладные операции входа и завершения сессии."""

import re
from dataclasses import dataclass, field

from django.contrib.auth.hashers import check_password, make_password
from django.db import transaction
from django.utils import timezone
from django.views.decorators.debug import sensitive_variables

from modules.accounts import repository
from modules.accounts.login_alerts import record_attempt
from modules.accounts.models import AccountStatus


INVALID_CREDENTIALS = "Неверный логин или пароль"
INACTIVE_MESSAGES = {
    AccountStatus.PENDING: "Подтвердите адрес почты перед входом.",
    AccountStatus.BLOCKED: "Учётная запись заблокирована.",
    AccountStatus.CLOSED: "Учётная запись закрыта.",
}
SESSION_TOKEN = re.compile(r"[A-Za-z0-9_-]{43}")


@dataclass(frozen=True)
class SignInResult:
    token: str | None = field(default=None, repr=False)
    error: str | None = None


@sensitive_variables()
@transaction.atomic
def sign_in(email, password, ip):
    account = repository.find_account(email, lock=True)
    if account is None or not account.password_hash:
        make_password(password)
        record_attempt(account=account, ip=ip, success=False)
        return SignInResult(error=INVALID_CREDENTIALS)
    if not check_password(password, account.password_hash):
        record_attempt(account=account, ip=ip, success=False)
        return SignInResult(error=INVALID_CREDENTIALS)
    if account.status != AccountStatus.ACTIVE:
        record_attempt(account=account, ip=ip, success=False)
        return SignInResult(error=INACTIVE_MESSAGES.get(account.status, INVALID_CREDENTIALS))
    _, token = repository.issue_session(user=account, ip=ip)
    record_attempt(account=account, ip=ip, success=True)
    return SignInResult(token=token)


@sensitive_variables()
def current_session(token):
    if not token or not SESSION_TOKEN.fullmatch(token):
        return None
    session = repository.find_session(token)
    if session and session.user.status == AccountStatus.ACTIVE:
        return session
    return None


@transaction.atomic
def record_invalid_attempt(ip, *, email=None):
    account = repository.find_account(email, lock=True) if email else None
    record_attempt(account=account, ip=ip, success=False)


@sensitive_variables()
def sign_out(session):
    session.ended_at = timezone.now()
    session.save(update_fields=["ended_at"])
