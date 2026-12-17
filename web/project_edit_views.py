from django import forms
from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.core.paginator import Paginator
from django.http import Http404, HttpResponse, HttpResponseBadRequest
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_safe

from modules.access.users import get_user
from modules.moderation.repository import get_setting
from modules.projects import editing
from web.auth_views import request_account
from web.project_forms import ProjectMetadataForm


class EditLockForm(forms.Form):
    lock_key = forms.CharField(max_length=64, widget=forms.HiddenInput)


class ProjectEditForm(ProjectMetadataForm, EditLockForm):
    pass


@never_cache
@require_http_methods(["GET", "POST"])
def project_edit(request, project_id):
    account = request_account(request)
    if account is None:
        return redirect("sign_in")
    edit = {"user_id": account.pk, "project_id": project_id, "duration_minutes": int(get_setting("project_lock_minutes"))}
    action = request.POST.get("action") if request.method == "POST" else None
    try:
        if action == "start":
            editing.acquire_lock(**edit)
            return redirect("project_edit", project_id=project_id)
        if action in {"cancel", "renew"}:
            lock_form = EditLockForm(request.POST)
            if not lock_form.is_valid():
                return HttpResponseBadRequest("Откройте редактирование заново.")
            if action == "renew":
                editing.renew_lock(**edit, lock_key=lock_form.cleaned_data["lock_key"])
                return HttpResponse(status=204)
            editing.finish_edit(**edit, lock_key=lock_form.cleaned_data["lock_key"])
            return redirect("project_detail", project_id=project_id)
        project = editing.open_editor(**edit)
        initial = {field: getattr(project, field) for field in ("subject_id", "title", "topic", "description")}
        initial["lock_key"] = str(project.lock_token)
        if request.method == "GET":
            form = ProjectEditForm(initial=initial)
            status = 200
        elif action == "save":
            form = ProjectEditForm(request.POST)
            status = 400
            if form.is_valid():
                changes = {field: form.cleaned_data[field] for field in initial if field != "lock_key"}
                try:
                    editing.finish_edit(**edit, lock_key=form.cleaned_data["lock_key"], changes=changes)
                except ValidationError as invalid:
                    form.add_error("subject_id", invalid)
                else:
                    return redirect("project_detail", project_id=project_id)
        else:
            return HttpResponseBadRequest("Выберите действие с проектом.")
    except ObjectDoesNotExist:
        raise Http404 from None
    except editing.EditLockUnavailable as locked:
        if action == "renew":
            return HttpResponse(status=409)
        owner = None
        if locked.owner_id and locked.owner_id != account.pk:
            profile = get_user(locked.owner_id)
            owner = (profile and profile["full_name"]) or f"Пользователь №{locked.owner_id}"
        return render(request, "project_edit.html", {
            "account": account, "project": locked.project, "lock_owner": owner,
        }, status=409)
    return render(request, "project_edit.html", {
        "account": account, "project": project, "form": form, "duration_minutes": edit["duration_minutes"],
    }, status=status)


HISTORY_LABELS = {"subject": "Предмет", "title": "Название проекта", "topic": "Тема", "description": "Описание"}


def _visible_value(field, value):
    return value["name"] if field == "subject" else value


@never_cache
@require_safe
def project_history(request, project_id):
    account = request_account(request)
    if account is None:
        return redirect("sign_in")
    try:
        project, history = editing.project_history(account.pk, project_id)
    except ObjectDoesNotExist:
        raise Http404 from None
    page = Paginator(history, 20).get_page(request.GET.get("page"))
    entries = [
        (revision, [(HISTORY_LABELS[field], _visible_value(field, previous),
                     _visible_value(field, revision.current_values[field]))
                    for field, previous in revision.previous_values.items()])
        for revision in page
    ]
    return render(request, "project_history.html", {
        "account": account, "project": project, "page": page, "entries": entries,
    })
