"""Обработка очереди SMTP с транзакционным захватом письма."""

from datetime import timedelta
from time import monotonic

from django.db import transaction
from django.utils import timezone
from django.views.decorators.debug import sensitive_variables

from integrations.mail.smtp import send_mail

from .mail_content import open_for_delivery
from .models import EmailOutbox, EmailStatus


RETRY_MINUTES = (1, 5, 15, 60)
MAX_AGE = timedelta(hours=48)


def _next_delay(attempts):
    return timedelta(minutes=RETRY_MINUTES[min(attempts - 1, len(RETRY_MINUTES) - 1)])


@sensitive_variables()
@transaction.atomic
def _deliver_one():
    now = timezone.now()
    item = (
        EmailOutbox.objects.filter(status=EmailStatus.QUEUED, next_try_at__lte=now)
        .order_by("next_try_at", "pk").select_for_update(skip_locked=True).first()
    )
    if item is None:
        return None
    deadline = item.created_at + MAX_AGE
    if now >= deadline:
        item.status = EmailStatus.FAILED
        item.save(update_fields=["status"])
        return False
    try:
        content = open_for_delivery(item)
    except ValueError:
        accepted = False
    else:
        result = send_mail(
            to_address=item.to_address, subject=content.subject, text=content.text, html=content.html,
            message_id=f"<lr4-outbox-{item.pk}@lr4.local>",
        )
        accepted = result.accepted

    finished_at = timezone.now()
    item.attempts += 1
    if accepted:
        item.status = EmailStatus.SENT
        item.sent_at = finished_at
    elif finished_at >= deadline:
        item.status = EmailStatus.FAILED
    else:
        item.next_try_at = min(finished_at + _next_delay(item.attempts), deadline)
    item.save(update_fields=["attempts", "status", "sent_at", "next_try_at"])
    return accepted


def deliver_due_letters():
    """Вернуть число отправленных и отложенных или просроченных писем."""
    sent = failures = 0
    deadline = monotonic() + 40
    while monotonic() < deadline:
        accepted = _deliver_one()
        if accepted is None:
            break
        sent += accepted
        failures += not accepted
    return sent, failures
