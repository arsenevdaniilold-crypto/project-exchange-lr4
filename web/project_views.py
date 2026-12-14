"""Карточка проекта и потоковая выдача файла через сервер."""

from django.core.exceptions import PermissionDenied
from django.http import FileResponse, Http404
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe

from integrations.storage import ObjectNotFound, StorageUnavailable, storage_from_environment
from modules.moderation import grading
from modules.projects import comments, repository
from modules.projects.models import ProjectStatus
from modules.projects.permissions import can_view_project
from web.auth_views import request_account
from web.comment_views import CommentForm
from web.grade_views import GradeForm


class DownloadStream:
    def __init__(self, source):
        self.source = source
        self.read = source.__enter__().read

    def close(self):
        self.source.__exit__(None, None, None)


def _visible_project(account, project_id):
    project = repository.find_active_project(project_id)
    if project is None:
        raise Http404
    if not can_view_project(account.pk, project):
        raise PermissionDenied
    return project


@never_cache
@require_safe
def project_detail(request, project_id):
    account = request_account(request)
    if account is None:
        return redirect("sign_in")
    project = _visible_project(account, project_id)
    grade_form = None
    if grading.can_grade(account.pk, project):
        grade_form = GradeForm(initial=grading.draft_grade(account.pk, project.pk))
    received = grading.received_grades(account.pk, [project.pk]) if project.author_id == account.pk else {}
    return render(request, "project_detail.html", {
        "account": account, "project": project,
        "show_status_reason": project.author_id == account.pk,
        "comments": repository.project_comments(project.pk),
        "comment_form": CommentForm() if project.status == ProjectStatus.APPROVED else None,
        "can_manage_comments": comments.can_manage_comments(account.pk, project),
        "grade_form": grade_form, "received_grades": received.get(project.pk, []),
        "visible_rating": grading.visible_rating(account.pk, project),
    })


@never_cache
@require_safe
def project_download(request, project_id):
    account = request_account(request)
    if account is None:
        return redirect("sign_in")
    project = _visible_project(account, project_id)
    try:
        stream = DownloadStream(storage_from_environment().get(project.file_key))
    except ObjectNotFound:
        raise Http404("Файл проекта не найден.") from None
    except StorageUnavailable:
        return render(request, "project_file_unavailable.html", {"account": account, "project": project}, status=503)
    response = FileResponse(stream, as_attachment=True, filename=project.file_name, content_type="application/octet-stream")
    response.block_size = 64 * 1024
    response["Content-Length"] = project.file_size
    return response
