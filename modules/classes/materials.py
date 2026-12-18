from pathlib import PureWindowsPath

from django.core.exceptions import PermissionDenied
from django.db import transaction

from common.uploads import validate_document
from integrations.storage import StorageUnavailable, new_file_key, storage_from_environment
from modules.audit.errors import OperationError, report_error
from modules.audit.service import record

from . import repository, service
from .models import ClassMaterial


def material_list(class_id):
    return ClassMaterial.objects.filter(study_class_id=class_id).order_by("-uploaded_at", "-pk")


def referenced_files(keys):
    return set(ClassMaterial.objects.filter(file_key__in=keys).values_list("file_key", flat=True))


def _require_teacher(user_id, class_id):
    if not service.is_teacher_of(user_id, class_id):
        raise PermissionDenied


def _discard(key):
    try:
        storage_from_environment().delete(key)
    except StorageUnavailable:
        report_error(OperationError.STORAGE_CLEANUP_FAILED)


def upload(*, user_id, class_id, title, attachment):
    _require_teacher(user_id, class_id)
    name = PureWindowsPath(attachment.name).name
    validate_document(name, attachment)
    key = new_file_key()
    attachment.seek(0)
    storage_from_environment().put(key, attachment)
    try:
        with transaction.atomic(durable=True):
            repository.find_class(class_id, lock=True)
            _require_teacher(user_id, class_id)
            item = ClassMaterial.objects.create(study_class_id=class_id, title=title, file_key=key,
                                                file_name=name, uploaded_by_id=user_id)
            record(user_id=user_id, action="create", entity_type="class_material", entity_id=item.pk,
                   new_value={"class_id": class_id})
    except Exception:
        if not ClassMaterial.objects.filter(file_key=key).exists():
            _discard(key)
        raise


def download(user_id, class_id, material_id):
    if not service.is_teacher_of(user_id, class_id) and not service.is_student_of(user_id, class_id):
        raise PermissionDenied
    return material_list(class_id).get(pk=material_id)


@transaction.atomic
def remove(user_id, class_id, material_id):
    repository.find_class(class_id, lock=True)
    _require_teacher(user_id, class_id)
    item = material_list(class_id).select_for_update().get(pk=material_id)
    item.delete()
    record(user_id=user_id, action="delete", entity_type="class_material", entity_id=material_id,
           old_value={"class_id": class_id})
    transaction.on_commit(lambda: _discard(item.file_key))
