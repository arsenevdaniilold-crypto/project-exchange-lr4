from django import forms
from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.core.paginator import Paginator
from django.http import Http404, HttpResponseBadRequest
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from modules.projects import repository, subject_admin
from web.auth_views import request_account


class SubjectNameForm(forms.Form):
    name = forms.CharField(label="Название предмета", max_length=180)


@never_cache
@require_http_methods(["GET", "POST"])
def subjects_page(request):
    account = request_account(request)
    if account is None:
        return redirect("sign_in")
    subject_admin.require_subject_admin(account.pk)
    form = SubjectNameForm(request.POST if request.method == "POST" else None)
    status = 200
    if request.method == "POST":
        status = 400
        if form.is_valid():
            try:
                subject_admin.create_subject(account.pk, form.cleaned_data["name"])
            except ValidationError as invalid:
                form.add_error("name", invalid)
            else:
                return redirect("subjects_admin")
    page = Paginator(repository.subjects(), 30).get_page(request.GET.get("page"))
    return render(request, "subjects_admin.html", {"account": account, "form": form, "page": page}, status=status)


@never_cache
@require_http_methods(["GET", "POST"])
def subject_editor(request, subject_id):
    account = request_account(request)
    if account is None:
        return redirect("sign_in")
    subject_admin.require_subject_admin(account.pk)
    try:
        subject = repository.subjects().get(pk=subject_id)
        form = SubjectNameForm(request.POST if request.method == "POST" else None, initial={"name": subject.name})
        status = 200
        if request.method == "POST":
            status = 400
            action = request.POST.get("action")
            try:
                if action == "delete":
                    subject_admin.delete_subject(account.pk, subject_id)
                    return redirect("subjects_admin")
                if action != "rename":
                    return HttpResponseBadRequest("Выберите действие с предметом.")
                if form.is_valid():
                    subject_admin.rename_subject(account.pk, subject_id, form.cleaned_data["name"])
                    return redirect("subjects_admin")
            except ValidationError as invalid:
                form.add_error(None, invalid)
    except ObjectDoesNotExist:
        raise Http404 from None
    return render(request, "subject_editor.html", {"account": account, "subject": subject, "form": form}, status=status)
