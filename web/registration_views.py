from django import forms
from django.shortcuts import render
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters, sensitive_variables
from django.views.decorators.http import require_http_methods

from modules.accounts.repository import find_account


class RegistrationForm(forms.Form):
    full_name = forms.CharField(label="Имя и фамилия", max_length=180,
                                widget=forms.TextInput(attrs={"autocomplete": "name"}))
    email = forms.EmailField(label="Почта", max_length=254,
                             widget=forms.EmailInput(attrs={"autocomplete": "email"}))
    password = forms.CharField(
        label="Пароль", max_length=256, strip=False,
        help_text="Не меньше восьми символов, хотя бы одна буква и одна цифра.",
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )
    consent = forms.BooleanField(label="Согласен на обработку персональных данных для регистрации")

    def clean_email(self):
        email = self.cleaned_data["email"].lower()
        if find_account(email) is not None:
            raise forms.ValidationError("Этот адрес уже зарегистрирован.")
        return email

    def clean_password(self):
        password = self.cleaned_data["password"]
        if len(password) < 8 or not any(char.isalpha() for char in password) or not any(char.isdecimal() for char in password):
            raise forms.ValidationError("Пароль должен содержать не меньше восьми символов, включая букву и цифру.")
        return password


@never_cache
@require_http_methods(["GET", "POST"])
@sensitive_post_parameters("full_name", "email", "password")
@sensitive_variables()
def register(request):
    form = RegistrationForm(request.POST if request.method == "POST" else None)
    verified = request.method == "POST" and form.is_valid()
    return render(request, "register.html", {"form": form, "verified": verified},
                  status=400 if request.method == "POST" and not verified else 200)
