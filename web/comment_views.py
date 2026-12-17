from django import forms
from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.http import Http404, JsonResponse
from django.shortcuts import redirect, render
from django.template.loader import render_to_string
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from modules.moderation import reviews
from modules.projects import comments
from web.auth_views import request_account


class CommentForm(forms.Form):
    body = forms.CharField(label="Комментарий", max_length=2000, widget=forms.Textarea(attrs={"rows": 3}))
    value = forms.IntegerField(label="Оценка от 1 до 5 (необязательно)", min_value=1, max_value=5, required=False)

    def __init__(self, *args, show_rating=True, **kwargs):
        super().__init__(*args, **kwargs)
        if not show_rating:
            del self.fields["value"]


@never_cache
@require_POST
def add_project_comment(request, project_id):
    account = request_account(request)
    if account is None:
        return redirect("sign_in")
    form = CommentForm(request.POST)
    requested_json = request.headers.get("Accept") == "application/json"
    if form.is_valid():
        value = form.cleaned_data["value"]
        try:
            fields = {"user_id": account.pk, "project_id": project_id, "body": form.cleaned_data["body"]}
            if value is None:
                comment, can_manage = comments.publish_comment(**fields)
            else:
                comment, can_manage = reviews.publish_review(**fields, value=value)
        except ObjectDoesNotExist:
            raise Http404 from None
        except ValidationError as invalid:
            form.add_error("body" if value is None else "value", invalid)
        else:
            if not requested_json or value is not None:
                return redirect("project_detail", project_id=project_id)
            html = render_to_string("project_comment.html", {
                "comment": comment, "can_manage_comments": can_manage,
            }, request=request)
            return JsonResponse({"html": html}, status=201)
    if requested_json:
        return JsonResponse({"error": next(iter(form.errors.values()))[0]}, status=400)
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
        reviews.remove_public_comment(user_id=account.pk, project_id=project_id, comment_id=comment_id)
    except ObjectDoesNotExist:
        raise Http404 from None
    return redirect("project_detail", project_id=project_id)
