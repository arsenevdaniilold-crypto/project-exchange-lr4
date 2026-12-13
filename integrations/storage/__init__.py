"""Адаптер хранилища."""
from .s3 import IFileStorage, ObjectNotFound, StorageUnavailable, new_file_key, storage_from_environment

__all__ = ["IFileStorage", "ObjectNotFound", "StorageUnavailable", "new_file_key", "storage_from_environment"]
