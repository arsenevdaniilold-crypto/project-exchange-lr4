from datetime import timedelta

from django import forms
from django.core.exceptions import ObjectDoesNotExist
from django.db import DatabaseError, IntegrityError, transaction
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters, sensitive_variables
from django.views.decorators.http import require_http_methods

from integrations.directory.ldap import DirectoryUnavailable, directory_from_environment
from modules.access.users import find_group_and_department
from modules.accounts.models import EmailToken
from modules.accounts.repository import create_account, find_account, issue_email_token
from modules.audit.service import record
from modules.moderation.repository import get_setting
from modules.notifications.mail_content import public_origin
from modules.notifications.service import queue_email


CONFIRMATION_PATH = "/register/confirm/"


@sensitive_variables()
@transaction.atomic
def save_registration(form_data, identity, group):
    now = timezone.now()
    account = create_account(
        email=form_data["email"], password=form_data["password"], full_name=form_data["full_name"],
        pd_consent_at=now, ad_guid=identity.guid, group_id=group["id"], department_id=group["department_id"],
    )
    _, raw = issue_email_token(user=account, purpose=EmailToken.Purpose.CONFIRM,
                               expires_at=now + timedelta(hours=int(get_setting("email_token_hours"))))
    queue_email(
        to_address=account.email, template="confirmation",
        data={"full_name": account.full_name, "link": f"{public_origin()}{CONFIRMATION_PATH}#token={raw}"},
    )
    record(user_id=account.pk, action="create", entity_type="account", entity_id=account.pk,
           new_value={"status": "pending", "group_id": group["id"], "department_id": group["department_id"]})


class RegistrationForm(forms.Form):
    full_name = forms.CharField(label="Имя и фамилия", max_length=180,
                                widget=forms.TextInput(attrs={"autocomplete": "name"}))
    email = forms.EmailField(label="Почта", max_length=254,
                             widget=forms.EmailInput(attrs={"autocomplete": "email"}))
    password = forms.CharField(
        label="Пароль", max_length=256, strip=False,
        help_text="Не меньше восьми символов, хотя бы одна буква и одна цифра.",
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )
    consent = forms.BooleanField(label="Согласен на обработку персональных данных для регистрации")

    def clean_email(self):
        email = self.cleaned_data["email"].lower()
        if find_account(email) is not None:
            raise forms.ValidationError("Этот адрес уже зарегистрирован.")
        return email

    def clean_password(self):
        password = self.cleaned_data["password"]
        if len(password) < 8 or not any(char.isalpha() for char in password) or not any(char.isdecimal() for char in password):
            raise forms.ValidationError("Пароль должен содержать не меньше восьми символов, включая букву и цифру.")
        return password


@never_cache
@require_http_methods(["GET", "POST"])
@sensitive_post_parameters("full_name", "email", "password")
@sensitive_variables()
def register(request):
    form = RegistrationForm(request.POST if request.method == "POST" else None)
    if request.method != "POST":
        return render(request, "register.html", {"form": form})
    if not form.is_valid():
        return render(request, "register.html", {"form": form}, status=400)
    try:
        identity = directory_from_environment().find_user(form.cleaned_data["email"])
        if identity.unavailable:
            raise DirectoryUnavailable
    except DirectoryUnavailable as error:
        form.add_error(None, str(error))
        return render(request, "register.html", {"form": form}, status=503)
    if identity.value is None:
        form.add_error("email", "Этот адрес не найден в единой учётной системе.")
        return render(request, "register.html", {"form": form}, status=400)
    group = find_group_and_department(identity.value.group_dns)
    if group is None:
        form.add_error(None, "Учебная группа не найдена. Обратитесь к администратору.")
        return render(request, "register.html", {"form": form}, status=400)
    try:
        save_registration(form.cleaned_data, identity.value, group)
    except (DatabaseError, ObjectDoesNotExist, ValueError) as error:
        constraint = getattr(getattr(error.__cause__, "diag", None), "constraint_name", None)
        if isinstance(error, IntegrityError) and constraint in {"account_email_unique_lower", "user_account_ad_guid_key"}:
            form.add_error("email", "Для этого адреса или пользователя уже есть учётная запись.")
            return render(request, "register.html", {"form": form}, status=409)
        form.add_error(None, "Сервис временно недоступен, повторите позже.")
        return render(request, "register.html", {"form": form}, status=503)
    return render(request, "registration_queued.html", status=201)
