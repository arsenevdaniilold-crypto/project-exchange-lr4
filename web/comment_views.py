from django import forms
from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.http import Http404, JsonResponse
from django.shortcuts import redirect, render
from django.template.loader import render_to_string
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from modules.projects import comments, repository
from web.auth_views import request_account


class CommentForm(forms.Form):
    body = forms.CharField(label="Комментарий", max_length=2000, widget=forms.Textarea(attrs={"rows": 3}))


@never_cache
@require_POST
def add_project_comment(request, project_id):
    account = request_account(request)
    if account is None:
        return redirect("sign_in")
    form = CommentForm(request.POST)
    requested_json = request.headers.get("Accept") == "application/json"
    if form.is_valid():
        try:
            comment = comments.publish_comment(user_id=account.pk, project_id=project_id, **form.cleaned_data)
        except ObjectDoesNotExist:
            raise Http404 from None
        except ValidationError as invalid:
            form.add_error("body", invalid)
        else:
            if not requested_json:
                return redirect("project_detail", project_id=project_id)
            project = repository.find_active_project(project_id)
            if project is None:
                raise Http404
            html = render_to_string("project_comment.html", {
                "comment": comment, "project": project,
                "can_manage_comments": comments.can_manage_comments(account.pk, project),
            }, request=request)
            return JsonResponse({"html": html}, status=201)
    if requested_json:
        return JsonResponse({"error": "Введите комментарий длиной до 2000 символов."}, status=400)
    return render(request, "comment_problem.html", {
        "account": account, "project_id": project_id, "form": form,
    }, status=400)


@never_cache
@require_POST
def delete_project_comment(request, project_id, comment_id):
    account = request_account(request)
    if account is None:
        return redirect("sign_in")
    try:
        comments.remove_comment(user_id=account.pk, project_id=project_id, comment_id=comment_id)
    except ObjectDoesNotExist:
        raise Http404 from None
    return redirect("project_detail", project_id=project_id)
