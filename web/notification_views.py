from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST, require_safe

from modules.notifications import service
from modules.projects.permissions import can_view_project
from modules.projects.repository import active_projects
from web.auth_views import request_account


@never_cache
@require_safe
def notification_list(request):
    account = request_account(request)
    if account is None:
        return redirect("sign_in")
    page = Paginator(service.inbox(account.pk), 20).get_page(request.GET.get("page"))
    project_ids = {notice.project_id for notice in page if notice.project_id}
    visible_ids = {
        project.pk for project in active_projects().filter(pk__in=project_ids)
        if can_view_project(account.pk, project)
    }
    return render(request, "notifications.html", {
        "account": account, "page": page, "visible_ids": visible_ids,
    })


@never_cache
@require_POST
def read_notification(request, notice_id):
    account = request_account(request)
    if account is None:
        return redirect("sign_in")
    if not service.mark_read(account.pk, notice_id):
        raise PermissionDenied
    return redirect("notification_list")


@never_cache
@require_POST
def read_all_notifications(request):
    account = request_account(request)
    if account is None:
        return redirect("sign_in")
    service.mark_all_read(account.pk)
    return redirect("notification_list")
