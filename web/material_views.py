from django import forms
from django.core.exceptions import ObjectDoesNotExist, PermissionDenied
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST, require_safe

from common.uploads import UploadValidationError
from integrations.storage import ObjectNotFound, StorageUnavailable, storage_from_environment
from modules.classes import materials, service
from web.auth_views import request_account
from web.project_views import DownloadStream


class MaterialForm(forms.Form):
    title = forms.CharField(label="Название материала", max_length=180)
    attachment = forms.FileField(label="Файл", max_length=255, help_text="DOC, DOCX, XLS или XLSX до 15 МБ.")


@never_cache
@require_POST
def material_upload(request, class_id):
    account = request_account(request)
    if account is None:
        return redirect("sign_in")
    if not service.is_teacher_of(account.pk, class_id):
        raise PermissionDenied
    form = MaterialForm(request.POST, request.FILES)
    status = 400
    if form.is_valid():
        try:
            materials.upload(user_id=account.pk, class_id=class_id, **form.cleaned_data)
        except UploadValidationError as invalid:
            form.add_error("attachment", str(invalid))
        except StorageUnavailable as error:
            form.add_error(None, str(error))
            status = 503
        else:
            return redirect("class_detail", class_id=class_id)
    return render(request, "material_problem.html", {"account": account, "class_id": class_id, "form": form},
                  status=status)


@never_cache
@require_safe
def material_download(request, class_id, material_id):
    account = request_account(request)
    if account is None:
        return redirect("sign_in")
    try:
        item = materials.download(account.pk, class_id, material_id)
        stream = DownloadStream(storage_from_environment().get(item.file_key))
    except (ObjectDoesNotExist, ObjectNotFound):
        raise Http404 from None
    except StorageUnavailable as error:
        return HttpResponse(str(error), status=503)
    return FileResponse(stream, as_attachment=True, filename=item.file_name or item.title,
                        content_type="application/octet-stream")


@never_cache
@require_POST
def material_remove(request, class_id, material_id):
    account = request_account(request)
    if account is None:
        return redirect("sign_in")
    try:
        materials.remove(account.pk, class_id, material_id)
    except ObjectDoesNotExist:
        raise Http404 from None
    return redirect("class_detail", class_id=class_id)
