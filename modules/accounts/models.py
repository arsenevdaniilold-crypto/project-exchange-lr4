"""Таблицы модуля «Учётные записи и вход»."""

from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower
from django.utils import timezone


class AccountStatus(models.TextChoices):
    PENDING = "pending", "Ожидает подтверждения"
    ACTIVE = "active", "Активна"
    BLOCKED = "blocked", "Заблокирована"
    CLOSED = "closed", "Закрыта"
    DELETED = "deleted", "Удалена"


class UserAccount(models.Model):
    email = models.EmailField(null=True)
    full_name = models.CharField(max_length=180, null=True)
    password_hash = models.CharField(max_length=128, null=True)
    status = models.CharField(max_length=8, choices=AccountStatus, default=AccountStatus.PENDING)
    ad_guid = models.UUIDField(unique=True, null=True)
    department_id = models.PositiveBigIntegerField(null=True)
    group_id = models.PositiveBigIntegerField(null=True)
    pd_consent_at = models.DateTimeField(null=True)
    registered_at = models.DateTimeField(default=timezone.now)
    last_login_alert_at = models.DateTimeField(null=True)

    class Meta:
        db_table = 'accounts"."user_account'
        constraints = [
            models.UniqueConstraint(Lower("email"), name="account_email_unique_lower"),
            models.CheckConstraint(
                condition=Q(status__in=AccountStatus.values),
                name="account_status_valid",
            ),
            models.CheckConstraint(
                condition=~Q(status__in=("pending", "active")) | Q(pd_consent_at__isnull=False),
                name="account_consent_required",
            ),
            models.CheckConstraint(
                condition=Q(password_hash__isnull=True) | Q(
                    password_hash__regex=r"^bcrypt_sha256\$\$2[aby]\$(0[4-9]|[12][0-9]|3[01])\$[./A-Za-z0-9]{53}$",
                ),
                name="account_password_hash_only",
            ),
        ]


class ProfileNameRevision(models.Model):
    user = models.ForeignKey(UserAccount, on_delete=models.PROTECT)
    previous_name = models.CharField(max_length=180, null=True)
    current_name = models.CharField(max_length=180)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = 'accounts"."profile_name_revision'


class UserSession(models.Model):
    user = models.ForeignKey(UserAccount, on_delete=models.PROTECT)
    token_hash = models.CharField(max_length=64, unique=True)
    ip = models.GenericIPAddressField()
    created_at = models.DateTimeField(default=timezone.now)
    last_seen_at = models.DateTimeField(default=timezone.now)
    ended_at = models.DateTimeField(null=True)

    class Meta:
        db_table = 'accounts"."user_session'
        constraints = [
            models.CheckConstraint(
                condition=Q(token_hash__regex=r"^[0-9a-f]{64}$"),
                name="session_token_hash_only",
            ),
        ]


class EmailToken(models.Model):
    class Purpose(models.TextChoices):
        CONFIRM = "confirm", "Подтверждение почты"
        RESET = "reset", "Восстановление пароля"

    user = models.ForeignKey(UserAccount, on_delete=models.PROTECT)
    purpose = models.CharField(max_length=7, choices=Purpose)
    token_hash = models.CharField(max_length=64, unique=True)
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True)

    class Meta:
        db_table = 'accounts"."email_token'
        constraints = [
            models.CheckConstraint(
                condition=Q(purpose__in=("confirm", "reset")),
                name="email_token_purpose_valid",
            ),
            models.CheckConstraint(
                condition=Q(token_hash__regex=r"^[0-9a-f]{64}$"),
                name="email_token_hash_only",
            ),
        ]


class LoginLog(models.Model):
    user = models.ForeignKey(UserAccount, on_delete=models.PROTECT, null=True)
    ip = models.GenericIPAddressField()
    success = models.BooleanField()
    attempted_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = 'accounts"."login_log'
        indexes = [models.Index(fields=["user", "-attempted_at"], name="login_user_recent_attempts_idx")]
