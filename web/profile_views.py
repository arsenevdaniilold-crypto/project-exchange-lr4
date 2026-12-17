from django import forms
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters, sensitive_variables
from django.views.decorators.http import require_http_methods

from modules.access.users import profile_affiliation
from modules.accounts.profile import change_name
from web.auth_views import request_account


class ProfileForm(forms.Form):
    full_name = forms.CharField(label="Имя и фамилия", max_length=180,
                                widget=forms.TextInput(attrs={"autocomplete": "name"}))


@never_cache
@require_http_methods(["GET", "POST"])
@sensitive_post_parameters("full_name")
@sensitive_variables()
def profile(request, user_id=None):
    account = request_account(request)
    if account is None:
        return redirect("sign_in")
    if user_id is not None and user_id != account.pk:
        raise PermissionDenied
    if request.method == "POST":
        form = ProfileForm(request.POST)
        if form.is_valid():
            change_name(account.pk, form.cleaned_data["full_name"])
            return redirect("profile")
        status = 400
    else:
        form = ProfileForm(initial={"full_name": account.full_name})
        status = 200
    affiliation = profile_affiliation(account.group_id, account.department_id)
    return render(request, "profile.html", {"account": account, "form": form, **affiliation}, status=status)
