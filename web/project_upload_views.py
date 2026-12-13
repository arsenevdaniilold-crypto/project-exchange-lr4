from django import forms
from django.core.exceptions import ValidationError
from django.shortcuts import redirect, render
from django.views.decorators.debug import sensitive_variables
from django.views.decorators.http import require_http_methods

from common.uploads import UploadValidationError
from integrations.storage import StorageUnavailable
from modules.classes.models import MembershipRole
from modules.classes.service import get_classes_of
from modules.projects import repository
from modules.projects.quota import DailyUploadLimitReached
from modules.projects.upload import ProjectUploadFailed, upload_project
from web.auth_views import request_account


class ProjectUploadForm(forms.Form):
    class_id = forms.IntegerField(label="Класс", min_value=1, widget=forms.Select)
    subject_id = forms.TypedChoiceField(label="Предмет", coerce=int)
    title = forms.CharField(label="Название проекта", max_length=180)
    topic = forms.CharField(label="Тема", max_length=180)
    description = forms.CharField(label="Описание", max_length=5000, widget=forms.Textarea(attrs={"rows": 4}))
    attachment = forms.FileField(
        label="Файл проекта", max_length=255,
        help_text="DOC, DOCX, XLS или XLSX, до 15 МБ.",
        widget=forms.ClearableFileInput(attrs={"accept": ".doc,.docx,.xls,.xlsx"}),
    )


@sensitive_variables()
@require_http_methods(["GET", "POST"])
def project_upload(request):
    account = request_account(request)
    if account is None:
        return redirect("sign_in")
    memberships = list(get_classes_of(account.pk).filter(member_role=MembershipRole.STUDENT))
    form = ProjectUploadForm(request.POST, request.FILES) if request.method == "POST" else ProjectUploadForm()
    form.fields["class_id"].widget.choices = [("", "Выберите класс")] + [
        (member.study_class_id, member.study_class.name) for member in memberships
    ]
    form.fields["subject_id"].choices = [("", "Выберите предмет")] + list(repository.subjects().values_list("pk", "name"))
    status = 200
    if request.method == "POST":
        status = 400
        if form.is_valid():
            try:
                project = upload_project(author_id=account.pk, **form.cleaned_data)
            except UploadValidationError as invalid:
                form.add_error("attachment", str(invalid))
            except ValidationError as invalid:
                form.add_error(None, invalid)
            except DailyUploadLimitReached as limit:
                form.add_error(None, str(limit))
                status = 429
            except StorageUnavailable:
                form.add_error(None, "Хранилище недоступно, повторите загрузку позже.")
                status = 503
            except ProjectUploadFailed as failure:
                form.add_error(None, str(failure))
                status = 503
            else:
                return render(request, "project_uploaded.html", {"account": account, "project": project}, status=201)
    return render(request, "project_upload.html", {"account": account, "form": form, "memberships": memberships}, status=status)
