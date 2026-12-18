"""Суточное обслуживание с повторной проверкой срока под блокировкой проекта."""

from django.db import connection, transaction

from integrations.storage import storage_from_environment
from modules.accounts.repository import expire_account_data
from modules.audit.retention import expire_logs
from modules.audit.service import record
from modules.moderation.repository import grades_for
from modules.notifications.service import detach_project, expire_notifications
from modules.projects import retention


def expire_data():
    with connection.cursor() as cursor:
        cursor.execute("SELECT CURRENT_TIMESTAMP - interval '3 years'")
        cutoff = cursor.fetchone()[0]
    removed = 0
    storage = None
    for project_id in retention.expired_ids(cutoff).iterator(chunk_size=200):
        with transaction.atomic():
            project = retention.lock_expired(project_id, cutoff)
            if project is None:
                continue
            grades_for(project_id).delete()
            detach_project(project_id)
            retention.expire(project_id)
            if storage is None:
                storage = storage_from_environment()
            transaction.on_commit(lambda key=project.file_key: storage.delete(key))
            removed += 1
    with transaction.atomic():
        count = expire_logs(cutoff) + expire_account_data(cutoff) + expire_notifications(cutoff)
        record(user_id=None, action="delete", entity_type="retention", entity_id=1, reason="retention",
               new_value={"project_count": removed, "removed_count": count})
    return removed
