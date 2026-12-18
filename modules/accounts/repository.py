"""Операции хранения учётных записей без открытых паролей и токенов."""

import hashlib
import secrets

from django.contrib.auth.hashers import make_password
from django.db import connection
from django.db.models import Value
from django.db.models.functions import Lower
from django.views.decorators.debug import sensitive_variables

from modules.accounts.models import AccountStatus, EmailToken, LoginLog, ProfileNameRevision, UserAccount, UserSession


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
    accounts = UserAccount.objects.select_for_update(no_key=True) if lock else UserAccount.objects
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
def find_email_token(token, purpose):
    return EmailToken.objects.filter(
        token_hash=token_digest(token), purpose=purpose,
    ).first()


def invalidate_email_tokens(user_id, purpose, used_at):
    EmailToken.objects.filter(
        user_id=user_id, purpose=purpose, used_at__isnull=True,
    ).update(used_at=used_at)


def issue_session(*, user, ip):
    token = secrets.token_urlsafe(32)
    record = UserSession.objects.create(user=user, ip=ip, token_hash=token_digest(token))
    return record, token


def find_session(token):
    return UserSession.objects.select_related("user").filter(
        token_hash=token_digest(token), ended_at__isnull=True,
    ).first()


def end_sessions(user_id, at):
    UserSession.objects.filter(user_id=user_id, ended_at__isnull=True).update(ended_at=at)


def anonymize(account, at):
    end_sessions(account.pk, at)
    EmailToken.objects.filter(user=account).delete()
    ProfileNameRevision.objects.filter(user=account).delete()
    fields = ["email", "full_name", "ad_guid", "password_hash", "department_id", "group_id", "last_login_alert_at"]
    for field in fields:
        setattr(account, field, None)
    account.status = AccountStatus.DELETED
    account.save(update_fields=[*fields, "status"])


def record_login(*, user, ip, success):
    return LoginLog.objects.create(user=user, ip=ip, success=success)


def exceeded_login_attempt_limit(user_id, since, limit):
    recent = LoginLog.objects.filter(user_id=user_id, attempted_at__gt=since)
    return recent.order_by("-attempted_at")[limit:limit + 1].exists()


def expire_account_data(cutoff):
    with connection.cursor() as cursor:
        cursor.execute("SELECT accounts.expire_logins()")
        count = cursor.fetchone()[0]
    return count + ProfileNameRevision.objects.filter(created_at__lt=cutoff).delete()[0]
