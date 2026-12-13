"""Однократная инициализация администратора локальной установки."""

import os

from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.core.validators import validate_email
from django.db import transaction
from django.utils import timezone

from modules.access.models import Department, DepartmentLevel, Role, UserRole
from modules.access.repository import assign_role
from modules.accounts.models import AccountStatus
from modules.accounts.repository import create_account, find_account


class Command(BaseCommand):
    help = "Создать первого администратора после явного подтверждения согласия."

    def add_arguments(self, parser):
        parser.add_argument("--email", required=True)
        parser.add_argument("--name", required=True)
        parser.add_argument("--consent-confirmed", action="store_true")

    @transaction.atomic
    def handle(self, *args, **options):
        if not options["consent_confirmed"]:
            raise CommandError("Подтвердите получение согласия администратора.")
        password = os.environ.get("LR4_INITIAL_ADMIN_PASSWORD", "")
        if len(password) < 8 or not any(c.isalpha() for c in password) or not any(c.isdigit() for c in password):
            raise CommandError("Задайте LR4_INITIAL_ADMIN_PASSWORD: минимум 8 символов, буквы и цифры.")
        email = options["email"].strip().lower()
        try:
            validate_email(email)
        except ValidationError as error:
            raise CommandError("Укажите корректную почту администратора.") from error
        # Serialize first-admin creation against another bootstrap command.
        Department.objects.select_for_update().get(level=DepartmentLevel.UNIVERSITY)
        if UserRole.objects.filter(role=Role.ADMIN, department__isnull=True).exists():
            raise CommandError("Первый администратор уже создан.")
        if find_account(email) is not None:
            raise CommandError("Учётная запись с этой почтой уже существует.")
        user = create_account(
            email=email, password=password, full_name=options["name"],
            pd_consent_at=timezone.now(), status=AccountStatus.ACTIVE,
        )
        assign_role(user=user, role=Role.ADMIN)
        self.stdout.write(self.style.SUCCESS("Первый администратор создан."))
