from datetime import timedelta

from django.utils import timezone

from integrations.storage import storage_from_environment
from modules.classes import materials
from modules.notifications.service import remove_sent_before
from modules.projects import repository


def clean_storage():
    now = timezone.now()
    remove_sent_before(now - timedelta(days=30))
    storage = storage_from_environment()
    for keys in storage.older_than(now - timedelta(days=1)):
        used = repository.referenced_files(keys) | materials.referenced_files(keys)
        for key in set(keys) - used:
            storage.delete(key)
