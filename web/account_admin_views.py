from django import forms
from django.core.exceptions import ObjectDoesNotExist, PermissionDenied, ValidationError
from django.http import Http404, HttpResponseBadRequest
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters, sensitive_variables
from django.views.decorators.http import require_http_methods

from modules.access import account_status, administration, permissions, role_admin, users
from modules.access.models import Role
from modules.accounts.models import AccountStatus
from modules.accounts.repository import find_account
from web.auth_views import request_account


class AccountSearchForm(forms.Form):
    email = forms.EmailField(label="Почта пользователя", max_length=254)


class RoleGrantForm(forms.Form):
    role = forms.ChoiceField(label="Роль", choices=Role.choices)
    department_id = forms.IntegerField(label="Область действия", min_value=1, widget=forms.Select)


class RoleRevokeForm(forms.Form):
    assignment_id = forms.IntegerField(min_value=1)


class AccountStatusForm(forms.Form):
    status = forms.ChoiceField(label="Действие")
    reason = forms.ChoiceField(label="Основание", choices=[("", "Выберите основание"), *account_status.StatusReason.choices])


def _manageable_user(actor_id, user_id):
    if not administration.can_manage_accounts(actor_id):
        raise PermissionDenied
    target = users.get_user(user_id)
    if target is None:
        raise Http404
    if not permissions.has_role(actor_id, Role.ADMIN, target["department_id"]):
        raise PermissionDenied
    return target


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
    target = _manageable_user(actor.pk, user_id)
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
        "can_change_status": administration.can_change_account_status(actor.pk, user_id, target["department_id"]),
    }, status=status)


@never_cache
@require_http_methods(["GET", "POST"])
def account_status_view(request, user_id):
    actor = request_account(request)
    if actor is None:
        return redirect("sign_in")
    target = _manageable_user(actor.pk, user_id)
    if not administration.can_change_account_status(actor.pk, user_id, target["department_id"]):
        raise PermissionDenied
    choices = account_status.status_choices(target["status"])
    if request.method == "POST" and request.POST.get("action") == "delete":
        if request.POST.get("confirm") != "yes":
            return HttpResponseBadRequest("Подтвердите удаление персональных данных.")
        try:
            account_status.delete_account(actor.pk, user_id)
        except ValidationError as invalid:
            return HttpResponseBadRequest(invalid.messages[0])
        return redirect("account_search")
    form = AccountStatusForm(request.POST if request.method == "POST" else None)
    if AccountStatus.CLOSED in dict(choices):
        try:
            candidates = account_status.replacements(actor.pk, user_id)
        except PermissionDenied:
            choices = [(value, label) for value, label in choices if value != AccountStatus.CLOSED]
        else:
            if candidates is not None:
                form.fields["replacement_id"] = forms.TypedChoiceField(
                    label="Кому передать проекты при закрытии", required=False, coerce=int, empty_value=None,
                    choices=[("", "Выберите модератора"), *candidates],
                    help_text="" if candidates else "Сначала назначьте другого модератора в подразделении.",
                )
    form.fields["status"].choices = [("", "Выберите действие"), *choices]
    status = 200
    if request.method == "POST":
        status = 400
        if form.is_valid():
            try:
                account_status.change_status(admin_id=actor.pk, user_id=user_id, **form.cleaned_data)
            except ObjectDoesNotExist:
                raise Http404 from None
            except ValidationError as invalid:
                form.add_error(None, invalid)
            else:
                return redirect("account_status", user_id=user_id)
    return render(request, "account_status.html", {
        "account": actor, "target": target, "target_status": AccountStatus(target["status"]).label,
        "form": form if choices else None,
    }, status=status)
