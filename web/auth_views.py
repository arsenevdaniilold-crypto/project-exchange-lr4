"""Вход и защищённая точка входа в личный кабинет."""

from django import forms
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from modules.accounts import authentication, repository


class SignInForm(forms.Form):
    email = forms.EmailField(label="Почта", widget=forms.EmailInput(attrs={"autocomplete": "username"}))
    password = forms.CharField(
        label="Пароль", max_length=256, strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}),
    )


@require_http_methods(["GET", "POST"])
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
                    authentication.SESSION_COOKIE, result.token,
                    secure=True, httponly=True, samesite="Lax",
                )
                return response
            error = result.error
        else:
            repository.record_login(user=None, ip=ip, success=False)
            error = authentication.INVALID_CREDENTIALS
    return render(request, "sign_in.html", {"form": form, "error": error})


@require_safe
def cabinet(request):
    session = authentication.current_session(request.COOKIES.get(authentication.SESSION_COOKIE))
    if not session:
        return redirect("sign_in")
    return render(request, "cabinet.html", {"account": session.user})


@require_POST
def sign_out(request):
    session = authentication.current_session(request.COOKIES.get(authentication.SESSION_COOKIE))
    if session:
        authentication.sign_out(session)
    response = redirect("sign_in")
    response.delete_cookie(authentication.SESSION_COOKIE, samesite="Lax")
    return response
