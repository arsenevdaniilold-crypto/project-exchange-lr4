"""Учёт частоты попыток входа и оповещение администраторов."""

from datetime import timedelta

from modules.access.models import Role
from modules.access.users import get_users_with_role
from modules.notifications.models import NotificationType
from modules.notifications.service import notify

from . import repository


LOGIN_ALERT_WINDOW = timedelta(minutes=1)
LOGIN_ALERT_LIMIT = 15


def record_attempt(*, account, ip, success):
    """Вызывается под блокировкой строки известной учётной записи."""
    attempt = repository.record_login(user=account, ip=ip, success=success)
    if account is None:
        return
    since = attempt.attempted_at - LOGIN_ALERT_WINDOW
    if account.last_login_alert_at and account.last_login_alert_at > since:
        return
    if not repository.exceeded_login_attempt_limit(account.pk, since, LOGIN_ALERT_LIMIT):
        return
    recipients = [admin for admin in get_users_with_role(Role.ADMIN, account.department_id) if admin["email"]]
    if not recipients:
        return
    for admin in recipients:
        notify(recipient_id=admin["id"], kind=NotificationType.ADMIN_ALERT,
               message=f"Более {LOGIN_ALERT_LIMIT} попыток входа за минуту в учётную запись №{account.pk}.")
    account.last_login_alert_at = attempt.attempted_at
    account.save(update_fields=["last_login_alert_at"])
