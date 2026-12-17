from django import forms
from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.core.paginator import Paginator
from django.http import Http404, HttpResponseBadRequest
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from modules.moderation import decisions, marks
from modules.projects.models import ProjectStatus
from modules.projects.moderation_api import ProjectChanged
from web.auth_views import request_account


class DecisionForm(forms.Form):
    decision = forms.ChoiceField(choices=[(ProjectStatus.APPROVED, "Одобрить"), (ProjectStatus.REJECTED, "Отклонить")])
    reason = forms.CharField(label="Причина отклонения", required=False, max_length=500, widget=forms.Textarea(attrs={"rows": 3}))


class WithdrawForm(forms.Form):
    category = forms.ChoiceField(label="Основание", choices=decisions.WithdrawalReason.choices)
    reason = forms.CharField(label="Причина снятия", max_length=500, widget=forms.Textarea(attrs={"rows": 3}))


@never_cache
@require_POST
def moderation_best_mark(request, project_id):
    account = request_account(request)
    if account is None:
        return redirect("sign_in")
    action = request.POST.get("action")
    if action not in {"mark", "unmark"}:
        return HttpResponseBadRequest("Выберите действие с отметкой.")
    try:
        marks.change_manual_mark(user_id=account.pk, project_id=project_id, selected=action == "mark")
    except ObjectDoesNotExist:
        raise Http404 from None
    except ValidationError as invalid:
        return HttpResponseBadRequest(invalid.messages[0])
    return redirect("project_detail", project_id=project_id)


@never_cache
@require_http_methods(["GET", "POST"])
def moderation_withdraw(request, project_id):
    account = request_account(request)
    if account is None:
        return redirect("sign_in")
    form = WithdrawForm(request.POST if request.method == "POST" else None)
    status = 200
    try:
        project = decisions.read_for_review(account.pk, project_id)
        if project.status != ProjectStatus.APPROVED:
            raise ProjectChanged
        if request.method == "POST":
            status = 400
            if form.is_valid():
                decisions.withdraw(moderator_id=account.pk, project_id=project_id, **form.cleaned_data)
                return redirect("project_detail", project_id=project_id)
    except ObjectDoesNotExist:
        raise Http404 from None
    except ProjectChanged:
        return render(request, "withdraw_project.html", {
            "account": account, "project": project, "unavailable": True,
        }, status=409)
    return render(request, "withdraw_project.html", {"account": account, "project": project, "form": form}, status=status)


@never_cache
@require_safe
def moderation_queue(request):
    account = request_account(request)
    if account is None:
        return redirect("sign_in")
    pending = Paginator(decisions.pending_for(account.pk), 20).get_page(request.GET.get("page"))
    return render(request, "moderation_queue.html", {"account": account, "pending": pending})


@never_cache
@require_http_methods(["GET", "POST"])
def moderation_review(request, project_id):
    account = request_account(request)
    if account is None:
        return redirect("sign_in")
    form = DecisionForm(request.POST if request.method == "POST" else None)
    result = 200
    try:
        project = decisions.read_for_review(account.pk, project_id)
        if request.method == "POST":
            result = 400
            if form.is_valid():
                decisions.decide(
                    moderator_id=account.pk, project_id=project_id,
                    status=form.cleaned_data["decision"], reason=form.cleaned_data["reason"],
                )
                return redirect("project_detail", project_id=project_id)
    except ObjectDoesNotExist:
        raise Http404 from None
    except ProjectChanged:
        form.add_error(None, "Проект уже обработан.")
        try:
            project = decisions.read_for_review(account.pk, project_id)
        except ObjectDoesNotExist:
            raise Http404 from None
        result = 409
    except ValidationError as invalid:
        form.add_error("reason", invalid)
    return render(request, "moderation_review.html", {
        "account": account, "project": project, "form": form,
    }, status=result)
