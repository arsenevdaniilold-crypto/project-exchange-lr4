from django import forms
from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.http import Http404
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters, sensitive_variables
from django.views.decorators.http import require_POST

from modules.moderation import grading
from web.auth_views import request_account


class GradeForm(forms.Form):
    value = forms.TypedChoiceField(label="Оценка", choices=[(value, value) for value in range(1, 6)], coerce=int)
    feedback = forms.CharField(label="Отзыв", max_length=2000, widget=forms.Textarea(attrs={"rows": 4}))


@never_cache
@require_POST
@sensitive_post_parameters("feedback")
@sensitive_variables()
def project_grade(request, project_id):
    account = request_account(request)
    if account is None:
        return redirect("sign_in")
    form = GradeForm(request.POST)
    status = 400
    try:
        grading.gradeable_project(project_id, account.pk)
        if form.is_valid():
            grading.grade_project(project_id=project_id, teacher_id=account.pk, **form.cleaned_data)
            return redirect("project_detail", project_id=project_id)
    except ObjectDoesNotExist:
        raise Http404("Проект недоступен для оценки.") from None
    except ValidationError as invalid:
        form.add_error(None, invalid)
        status = 409
    return render(request, "grade_problem.html", {
        "account": account, "project_id": project_id, "form": form,
    }, status=status)
