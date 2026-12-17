from django import forms
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from modules.moderation.settings import MAX_SETTING_INTEGER, can_manage_settings, read_settings, update_settings
from web.auth_views import request_account


class SystemSettingsForm(forms.Form):
    catalog_min_rating = forms.DecimalField(label="Минимальный рейтинг", min_value=1, max_value=5, decimal_places=2)
    catalog_min_grades = forms.IntegerField(label="Минимальное число оценок", min_value=1, max_value=MAX_SETTING_INTEGER)
    project_lock_minutes = forms.IntegerField(label="Блокировка редактирования, мин", min_value=1,
                                              max_value=MAX_SETTING_INTEGER)
    email_token_hours = forms.IntegerField(label="Срок действия ссылки из письма, ч", min_value=1,
                                           max_value=MAX_SETTING_INTEGER)


@never_cache
@require_http_methods(["GET", "POST"])
def system_settings(request):
    account = request_account(request)
    if account is None:
        return redirect("sign_in")
    if not can_manage_settings(account.pk):
        raise PermissionDenied
    status = 200
    if request.method == "POST":
        form = SystemSettingsForm(request.POST)
        if form.is_valid():
            update_settings(user_id=account.pk, **form.cleaned_data)
            return redirect("system_settings")
        status = 400
    else:
        form = SystemSettingsForm(initial=read_settings())
    return render(request, "system_settings.html", {"account": account, "form": form}, status=status)
