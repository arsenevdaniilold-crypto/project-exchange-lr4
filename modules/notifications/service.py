"""INotify: транзакционное создание уведомлений и постановка писем."""

from django.core.exceptions import ObjectDoesNotExist
from django.core.validators import validate_email
from django.db import transaction
from django.views.decorators.debug import sensitive_variables

from modules.access import users

from .models import EmailOutbox, Notification, NotificationType


@sensitive_variables()
def queue_email(*, to_address, template, data, notification_id=None):
    validate_email(to_address)
    if template != "notification":
        raise ValueError("Шаблон письма не зарегистрирован.")
    event = NotificationType(data["type"])
    return EmailOutbox.objects.create(
        to_address=to_address, subject="Учебные проекты", body=str(event.label), notification_id=notification_id,
    )


@sensitive_variables()
@transaction.atomic
def notify(*, recipient_id, kind, project_id=None):
    event = NotificationType(kind)
    receiver = users.get_user(recipient_id)
    if receiver is None:
        raise ObjectDoesNotExist("Получатель уведомления отсутствует.")
    validate_email(receiver["email"])
    notice = Notification.objects.create(recipient_id=recipient_id, type=event, project_id=project_id)
    queue_email(to_address=receiver["email"], template="notification", data={"type": event}, notification_id=notice.pk)
    return notice
