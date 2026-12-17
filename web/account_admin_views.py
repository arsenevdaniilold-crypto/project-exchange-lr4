from django import forms
from django.core.exceptions import ObjectDoesNotExist, PermissionDenied, ValidationError
from django.http import Http404, HttpResponseBadRequest
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters, sensitive_variables
from django.views.decorators.http import require_http_methods

from modules.access import administration, permissions, role_admin, users
from modules.access.models import Role
from modules.accounts.repository import find_account
from web.auth_views import request_account


class AccountSearchForm(forms.Form):
    email = forms.EmailField(label="Почта пользователя", max_length=254)


class RoleGrantForm(forms.Form):
    role = forms.ChoiceField(label="Роль", choices=Role.choices)
    department_id = forms.IntegerField(label="Область действия", min_value=1, widget=forms.Select)


class RoleRevokeForm(forms.Form):
    assignment_id = forms.IntegerField(min_value=1)


@never_cache
@require_http_methods(["GET", "POST"])
@sensitive_post_parameters("email")
@sensitive_variables()
def account_search(request):
    actor = request_account(request)
    if actor is None:
        return redirect("sign_in")
    if not administration.can_manage_accounts(actor.pk):
        raise PermissionDenied
    form = AccountSearchForm(request.POST if request.method == "POST" else None)
    status = 200
    if request.method == "POST":
        status = 400
        if form.is_valid():
            target = find_account(form.cleaned_data["email"])
            if target and permissions.has_role(actor.pk, Role.ADMIN, target.department_id):
                return redirect("account_roles", user_id=target.pk)
            form.add_error("email", "В доступных подразделениях учётная запись не найдена.")
    return render(request, "account_search.html", {"account": actor, "form": form}, status=status)


@never_cache
@require_http_methods(["GET", "POST"])
def account_roles(request, user_id):
    actor = request_account(request)
    if actor is None:
        return redirect("sign_in")
    if not administration.can_manage_accounts(actor.pk):
        raise PermissionDenied
    target = users.get_user(user_id)
    if target is None:
        raise Http404
    if not permissions.has_role(actor.pk, Role.ADMIN, target["department_id"]):
        raise PermissionDenied
    action = request.POST.get("action")
    departments = permissions.departments_for_role(actor.pk, Role.ADMIN)
    form = RoleGrantForm(request.POST if action == "grant" else None)
    form.fields["department_id"].widget.choices = [(entry["id"], entry["name"]) for entry in departments]
    error, status = "", 200
    if request.method == "POST":
        status = 400
        try:
            if action == "grant" and form.is_valid():
                role_admin.grant(admin_id=actor.pk, user_id=user_id, **form.cleaned_data)
                return redirect("account_roles", user_id=user_id)
            if action == "revoke":
                removal = RoleRevokeForm(request.POST)
                if not removal.is_valid():
                    return HttpResponseBadRequest("Выберите роль для снятия.")
                role_admin.revoke(admin_id=actor.pk, user_id=user_id, **removal.cleaned_data)
                return redirect("account_roles", user_id=user_id)
            if action != "grant":
                return HttpResponseBadRequest("Выберите действие с ролью.")
        except ObjectDoesNotExist:
            raise Http404 from None
        except ValidationError as invalid:
            error = " ".join(invalid.messages)
    return render(request, "account_roles.html", {
        "account": actor, "target": target, "form": form, "error": error,
        "assignments": role_admin.visible_roles(actor.pk, user_id, departments),
    }, status=status)
