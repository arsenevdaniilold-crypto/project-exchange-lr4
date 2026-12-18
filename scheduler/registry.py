"""Список зарегистрированных фоновых задач."""

from modules.audit.errors import OperationError, report_error
from modules.notifications.delivery import deliver_due_letters
from modules.reports.service import scheduled_reports
from modules.access.directory_sync import sync_groups

from .runner import Job
from .cleanup import clean_storage
from .retention import expire_data


def process_email_queue():
    _, failures = deliver_due_letters()
    if failures:
        report_error(OperationError.MAIL_DELIVERY_FAILED)


JOBS = (
    Job("email-outbox", 1, process_email_queue),
    Job("activity-reports", 60, scheduled_reports),
    Job("daily-cleanup", 1440, clean_storage),
    Job("retention", 1440, expire_data),
    Job("directory-sync", 1440, sync_groups),
)
