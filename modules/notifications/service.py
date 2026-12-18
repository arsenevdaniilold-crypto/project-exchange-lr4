"""INotify: транзакционное создание уведомлений и постановка писем."""

from django.core.exceptions import ObjectDoesNotExist
from django.db import transaction
from django.views.decorators.debug import sensitive_variables

from modules.access import users

from .mail_content import render_mail, seal
from .models import EmailOutbox, Notification, NotificationType


address_field = EmailOutbox._meta.get_field("to_address")


@sensitive_variables()
def queue_email(*, to_address, template, data, notification_id=None):
    address = address_field.clean(to_address, None)
    if template == "notification":
        template = NotificationType(data["type"]).value
    content = render_mail(template, data)
    encrypted = template in {"confirmation", "password_reset"}
    return EmailOutbox.objects.create(
        to_address=address, subject=content.subject, is_encrypted=encrypted,
        body=seal(content.text) if encrypted else content.text,
        html_body=seal(content.html) if encrypted else content.html, notification_id=notification_id,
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


def inbox(recipient_id):
    return Notification.objects.filter(recipient_id=recipient_id).order_by("-created_at", "-pk")


def erase_recipient_mail(recipient_id, address):
    EmailOutbox.objects.filter(notification__recipient_id=recipient_id).delete()
    if address:
        EmailOutbox.objects.filter(to_address__iexact=address).delete()


def remove_sent_before(cutoff):
    return EmailOutbox.objects.filter(status="sent", sent_at__lt=cutoff).delete()[0]


def detach_project(project_id):
    Notification.objects.filter(project_id=project_id).update(project_id=None)


def expire_notifications(cutoff):
    expired = Notification.objects.filter(created_at__lt=cutoff)
    EmailOutbox.objects.filter(notification__in=expired).update(notification_id=None)
    return expired.delete()[0]


def unread_count(recipient_id):
    return inbox(recipient_id).filter(is_read=False).count()


def mark_read(recipient_id, notice_id):
    return bool(inbox(recipient_id).filter(pk=notice_id).update(is_read=True))


def mark_all_read(recipient_id):
    inbox(recipient_id).filter(is_read=False).update(is_read=True)
