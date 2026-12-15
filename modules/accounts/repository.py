"""Операции хранения учётных записей без открытых паролей и токенов."""

import hashlib
import secrets

from django.contrib.auth.hashers import make_password
from django.db.models import Value
from django.db.models.functions import Lower
from django.views.decorators.debug import sensitive_variables

from modules.accounts.models import EmailToken, LoginLog, UserAccount, UserSession


@sensitive_variables()
def create_account(*, email, password, full_name, pd_consent_at, **directory):
    return UserAccount.objects.create(
        email=email.strip().lower(),
        full_name=full_name,
        password_hash=make_password(password),
        pd_consent_at=pd_consent_at,
        **directory,
    )


def find_account(email, *, lock=False):
    accounts = UserAccount.objects.select_for_update() if lock else UserAccount.objects
    return accounts.alias(normalized_email=Lower("email")).filter(
        normalized_email=Lower(Value(email.strip())),
    ).first()


def token_digest(token):
    return hashlib.sha256(token.encode("ascii")).hexdigest()


@sensitive_variables()
def issue_email_token(*, user, purpose, expires_at):
    token = secrets.token_urlsafe(32)
    record = EmailToken.objects.create(
        user=user, purpose=purpose, token_hash=token_digest(token), expires_at=expires_at,
    )
    return record, token


def lock_account(user_id):
    return UserAccount.objects.select_for_update().filter(pk=user_id).first()


@sensitive_variables()
def find_confirmation_token(token):
    return EmailToken.objects.filter(
        token_hash=token_digest(token), purpose=EmailToken.Purpose.CONFIRM,
    ).first()


def invalidate_confirmation_tokens(user_id, used_at):
    EmailToken.objects.filter(
        user_id=user_id, purpose=EmailToken.Purpose.CONFIRM, used_at__isnull=True,
    ).update(used_at=used_at)


def issue_session(*, user, ip):
    token = secrets.token_urlsafe(32)
    record = UserSession.objects.create(user=user, ip=ip, token_hash=token_digest(token))
    return record, token


def find_session(token):
    return UserSession.objects.select_related("user").filter(
        token_hash=token_digest(token), ended_at__isnull=True,
    ).first()


def record_login(*, user, ip, success):
    return LoginLog.objects.create(user=user, ip=ip, success=success)
