"""Изменение общего справочника предметов."""

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.db.models.deletion import ProtectedError

from modules.access.models import Role
from modules.access.permissions import has_role
from modules.audit.service import record

from .models import Subject


def require_subject_admin(user_id):
    if not has_role(user_id, Role.ADMIN, None):
        raise PermissionDenied


def _unique_name(name):
    return ValidationError(f"Предмет «{name}» уже есть в справочнике.")


def create_subject(user_id, name):
    require_subject_admin(user_id)
    with transaction.atomic():
        subject, created = Subject.objects.get_or_create(name=name)
        if not created:
            raise _unique_name(name)
        record(user_id=user_id, action="create", entity_type="subject", entity_id=subject.pk)
    return subject


def rename_subject(user_id, subject_id, name):
    try:
        with transaction.atomic():
            require_subject_admin(user_id)
            subject = Subject.objects.select_for_update().get(pk=subject_id)
            if subject.name != name:
                subject.name = name
                subject.save(update_fields=["name"])
                record(user_id=user_id, action="update", entity_type="subject", entity_id=subject_id)
    except IntegrityError as error:
        constraint = getattr(getattr(error.__cause__, "diag", None), "constraint_name", None)
        if constraint != "subject_name_key":
            raise
        raise _unique_name(name) from None


@transaction.atomic
def delete_subject(user_id, subject_id):
    require_subject_admin(user_id)
    subject = Subject.objects.select_for_update().get(pk=subject_id)
    try:
        subject.delete()
    except ProtectedError:
        raise ValidationError("Предмет используется в проектах. Удаление недоступно.") from None
    record(user_id=user_id, action="delete", entity_type="subject", entity_id=subject_id)
