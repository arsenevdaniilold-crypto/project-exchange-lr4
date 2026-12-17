"""Правило пароля для регистрации и восстановления доступа."""

from django.core.exceptions import ValidationError


def validate_account_password(password):
    if len(password) < 8 or not any(char.isalpha() for char in password) or not any(char.isdecimal() for char in password):
        raise ValidationError("Пароль должен содержать не меньше восьми символов, включая букву и цифру.")
    if len(password) > 256:
        raise ValidationError("Пароль должен содержать не больше 256 символов.")
