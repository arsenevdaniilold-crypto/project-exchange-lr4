import logging
from datetime import timedelta

from django import forms
from django.db import DatabaseError, transaction
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters, sensitive_variables
from django.views.decorators.http import require_http_methods

from modules.accounts.confirmation import EMAIL_TOKEN_PATTERN
from modules.accounts.models import AccountStatus, EmailToken
from modules.accounts.passwords import validate_account_password
from modules.accounts.recovery import reset_password
from modules.accounts.repository import find_account, issue_email_token
from modules.moderation.repository import get_setting
from modules.notifications.mail_content import public_origin
from modules.notifications.service import queue_email


logger = logging.getLogger(__name__)


class ResetRequestForm(forms.Form):
    email = forms.EmailField(label="Почта", max_length=254,
                             widget=forms.EmailInput(attrs={"autocomplete": "email"}))


class ResetPasswordForm(forms.Form):
    token = forms.RegexField(EMAIL_TOKEN_PATTERN, label="Код из письма", max_length=43, strip=False,
                             widget=forms.PasswordInput(attrs={"autocomplete": "off"}))
    password = forms.CharField(label="Новый пароль", max_length=256, strip=False,
                               validators=[validate_account_password],
                               widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}))


@sensitive_variables()
@transaction.atomic
def queue_password_reset(email):
    account = find_account(email, lock=True)
    if account is None or account.status != AccountStatus.ACTIVE:
        return
    expires_at = timezone.now() + timedelta(hours=int(get_setting("email_token_hours")))
    _, raw = issue_email_token(user=account, purpose=EmailToken.Purpose.RESET, expires_at=expires_at)
    link = f"{public_origin()}{reverse('password_reset_complete')}#token={raw}"
    queue_email(to_address=account.email, template="password_reset", data={"link": link})


@never_cache
@require_http_methods(["GET", "POST"])
@sensitive_post_parameters("email")
@sensitive_variables()
def request_password_reset(request):
    form = ResetRequestForm(request.POST if request.method == "POST" else None)
    if request.method == "GET":
        return render(request, "password_reset_request.html", {"form": form})
    if not form.is_valid():
        return render(request, "password_reset_request.html", {"form": form}, status=400)
    try:
        queue_password_reset(form.cleaned_data["email"])
    except (DatabaseError, ValueError):
        logger.error("Не удалось поставить письмо восстановления пароля в очередь.")
    return render(request, "password_reset_request.html", {"queued": True}, status=202)


@never_cache
@require_http_methods(["GET", "POST"])
@sensitive_post_parameters("token", "password")
@sensitive_variables()
def complete_password_reset(request):
    form = ResetPasswordForm(request.POST if request.method == "POST" else None)
    if request.method == "GET":
        return render(request, "password_reset_complete.html", {"form": form})
    if form.is_valid():
        if reset_password(form.cleaned_data["token"], form.cleaned_data["password"]):
            return render(request, "password_reset_complete.html", {"completed": True})
        return render(request, "password_reset_complete.html", {"form": ResetPasswordForm(), "invalid": True},
                      status=400)
    if form.cleaned_data.get("token"):
        form.fields["token"].widget = forms.HiddenInput()
    return render(request, "password_reset_complete.html", {"form": form}, status=400)
