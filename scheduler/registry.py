"""Список зарегистрированных фоновых задач."""

from modules.audit.errors import OperationError, report_error
from modules.notifications.delivery import deliver_due_letters

from .runner import Job


def process_email_queue():
    _, failures = deliver_due_letters()
    if failures:
        report_error(OperationError.MAIL_DELIVERY_FAILED)


JOBS = (Job("email-outbox", 1, process_email_queue),)
