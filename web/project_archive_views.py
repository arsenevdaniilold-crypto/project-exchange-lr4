from django import forms
from django.core.exceptions import ObjectDoesNotExist, PermissionDenied
from django.http import Http404
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST

from modules.projects.archive import ArchiveReason, archive_project
from modules.projects.permissions import can_manage_project
from modules.projects.repository import find_active_project
from web.auth_views import request_account


class ArchiveForm(forms.Form):
    reason = forms.ChoiceField(label="Основание", choices=ArchiveReason.choices)


@never_cache
@require_POST
def cancel_project(request, project_id):
    account = request_account(request)
    if account is None:
        return redirect("sign_in")
    try:
        archive_project(project_id=project_id, user_id=account.pk, cancel=True)
    except ObjectDoesNotExist:
        raise Http404 from None
    return redirect("cabinet")


@never_cache
@require_http_methods(["GET", "POST"])
def archive_project_view(request, project_id):
    account = request_account(request)
    if account is None:
        return redirect("sign_in")
    project = find_active_project(project_id)
    if project is None:
        raise Http404
    if not can_manage_project(account.pk, project):
        raise PermissionDenied
    form = ArchiveForm(request.POST if request.method == "POST" else None)
    if form.is_valid():
        try:
            archive_project(project_id=project_id, user_id=account.pk, **form.cleaned_data)
        except ObjectDoesNotExist:
            raise Http404 from None
        return redirect("cabinet")
    return render(request, "archive_project.html", {"account": account, "project": project, "form": form},
                  status=400 if request.method == "POST" else 200)
