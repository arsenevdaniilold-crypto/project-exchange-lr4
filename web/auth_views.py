"""Вход и защищённая точка входа в личный кабинет."""

from django import forms
from django.conf import settings
from django.core.paginator import Paginator
from django.db import connection, transaction
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters, sensitive_variables
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from modules.accounts import authentication
from modules.reports.service import report_departments
from modules.access.administration import can_manage_accounts
from modules.moderation.decisions import moderation_department_ids
from modules.moderation.grading import received_grades
from modules.moderation.settings import can_manage_settings
from modules.projects.repository import author_activity, projects_by_author


class SignInForm(forms.Form):
    email = forms.EmailField(label="Почта", max_length=254,
                             widget=forms.EmailInput(attrs={"autocomplete": "username"}))
    password = forms.CharField(
        label="Пароль", max_length=256, strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}),
    )


@sensitive_variables()
def request_account(request):
    session = authentication.current_session(request.COOKIES.get(settings.SESSION_COOKIE_NAME))
    return session.user if session else None


@sensitive_variables()
@require_http_methods(["GET", "POST"])
@sensitive_post_parameters("email", "password")
def sign_in(request):
    form = SignInForm(request.POST if request.method == "POST" else None)
    error = None
    if request.method == "POST":
        ip = request.META["REMOTE_ADDR"]
        if form.is_valid():
            result = authentication.sign_in(form.cleaned_data["email"], form.cleaned_data["password"], ip)
            if result.token:
                response = redirect("cabinet")
                response.set_cookie(
                    settings.SESSION_COOKIE_NAME, result.token,
                    secure=True, httponly=True, samesite="Lax",
                )
                return response
            error = result.error
        else:
            authentication.record_invalid_attempt(ip, email=form.cleaned_data.get("email"))
            error = authentication.INVALID_CREDENTIALS
    return render(request, "sign_in.html", {"form": form, "error": error})


@sensitive_variables()
@never_cache
@require_safe
def cabinet(request):
    session = authentication.current_session(request.COOKIES.get(settings.SESSION_COOKIE_NAME))
    if not session:
        return redirect("sign_in")
    nested = connection.in_atomic_block
    with transaction.atomic():
        if not nested:
            with connection.cursor() as cursor:
                cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        return _render_cabinet(request, session)


def _render_cabinet(request, session):
    page = Paginator(projects_by_author(session.user_id), 20).get_page(request.GET.get("page"))
    grades = received_grades(session.user_id, [project.pk for project in page])
    return render(request, "cabinet.html", {
        "account": session.user, "can_moderate": bool(moderation_department_ids(session.user_id)),
        "can_manage_settings": can_manage_settings(session.user_id),
        "can_manage_accounts": can_manage_accounts(session.user_id),
        "can_report": bool(report_departments(session.user_id)),
        "page": page, "activity": author_activity(session.user_id),
        "entries": [(project, grades.get(project.pk, [])) for project in page],
    })


@sensitive_variables()
@require_POST
def sign_out(request):
    session = authentication.current_session(request.COOKIES.get(settings.SESSION_COOKIE_NAME))
    if session:
        authentication.sign_out(session)
    response = redirect("sign_in")
    response.delete_cookie(settings.SESSION_COOKIE_NAME, samesite="Lax")
    return response
