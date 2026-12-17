from django import forms
from django.core.paginator import Paginator
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe

from modules.moderation.grading import public_ratings
from modules.projects.repository import best_projects, project_like_counts, published_by_subject, subjects
from web.auth_views import request_account


class SubjectSearchForm(forms.Form):
    subject = forms.TypedChoiceField(label="Предмет", coerce=int)

    def __init__(self, *args, allow_all=False, **kwargs):
        super().__init__(*args, **kwargs)
        subject = self.fields["subject"]
        subject.required = not allow_all
        subject.empty_value = None
        subject.choices = [("", "Все предметы" if allow_all else "Выберите предмет"),
                           *subjects().values_list("pk", "name")]


@never_cache
@require_safe
def project_search(request):
    account = request_account(request)
    if account is None:
        return redirect("sign_in")
    form = SubjectSearchForm(request.GET if "subject" in request.GET else None)
    data = {"account": account, "form": form}
    if form.is_valid():
        subject_id = form.cleaned_data["subject"]
        page = Paginator(published_by_subject(subject_id), 20).get_page(request.GET.get("page"))
        project_ids = [project.pk for project in page]
        ratings = public_ratings(project_ids)
        likes = project_like_counts(project_ids)
        data.update(page=page, subject_id=subject_id,
                    entries=[(project, ratings.get(project.pk), likes.get(project.pk, 0)) for project in page])
    return render(request, "project_search.html", data)


@never_cache
@require_safe
def project_catalog(request):
    account = request_account(request)
    if account is None:
        return redirect("sign_in")
    form = SubjectSearchForm(request.GET, allow_all=True)
    context = {"account": account, "form": form}
    if form.is_valid():
        subject_id = form.cleaned_data["subject"]
        page = Paginator(best_projects(subject_id), 20).get_page(request.GET.get("page"))
        ratings = public_ratings([project.pk for project in page])
        context.update(page=page, subject_id=subject_id,
                       entries=[(project, ratings.get(project.pk)) for project in page])
    return render(request, "project_catalog.html", context)
