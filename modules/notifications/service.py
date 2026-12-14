"""INotify: транзакционное создание уведомлений и постановка писем."""

from django.core.exceptions import ObjectDoesNotExist
from django.db import transaction
from django.views.decorators.debug import sensitive_variables

from modules.access import users

from .models import EmailOutbox, Notification, NotificationType


address_field = EmailOutbox._meta.get_field("to_address")


@sensitive_variables()
def queue_email(*, to_address, template, data, notification_id=None):
    address = address_field.clean(to_address, None)
    if template != "notification":
        raise ValueError("Шаблон письма не зарегистрирован.")
    event = NotificationType(data["type"])
    return EmailOutbox.objects.create(
        to_address=address, subject="Учебные проекты",
        body=data.get("message") or str(event.label), notification_id=notification_id,
    )


@sensitive_variables()
@transaction.atomic
def notify(*, recipient_id, kind, project_id=None, message=""):
    event = NotificationType(kind)
    receiver = users.get_user(recipient_id)
    if receiver is None:
        raise ObjectDoesNotExist("Получатель уведомления отсутствует.")
    address = address_field.clean(receiver["email"], None)
    notice = Notification.objects.create(recipient_id=recipient_id, type=event, project_id=project_id, message=message)
    queue_email(to_address=address, template="notification",
                data={"type": event, "message": message}, notification_id=notice.pk)
    return notice
