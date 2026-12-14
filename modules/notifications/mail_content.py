"""Подготовка писем и защита одноразовых ссылок в почтовой очереди."""

import os
from dataclasses import dataclass
from urllib.parse import urlsplit

from cryptography.fernet import Fernet, InvalidToken
from django.template.loader import render_to_string
from django.views.decorators.debug import sensitive_variables


SUBJECTS = {
    "confirmation": "Подтвердите адрес почты",
    "password_reset": "Восстановление пароля",
    "comment": "Новый комментарий",
    "like": "Новая отметка «Нравится»",
    "grade": "Выставлена оценка",
    "moderation": "Результат модерации проекта",
    "block": "Учётная запись заблокирована",
    "admin_alert": "Системное уведомление",
    "project_updated": "Учебный проект обновлён",
}
LINK_TEXT = {
    "confirmation": "Для завершения регистрации подтвердите адрес почты.",
    "password_reset": "Чтобы выбрать новый пароль, откройте ссылку восстановления.",
}


@dataclass(frozen=True)
class MailContent:
    subject: str
    text: str
    html: str


def _web_address(value):
    if any(char.isspace() or ord(char) < 32 or ord(char) == 127 or char == "\\" for char in value):
        raise ValueError("Недопустимый символ в адресе приложения.")
    address = urlsplit(value)
    if not address.hostname or address.username is not None or address.port == 0:
        raise ValueError("Некорректный адрес приложения.")
    return address


def public_origin():
    origin = _web_address(os.environ.get("LR4_PUBLIC_ORIGIN", "http://127.0.0.1:8000"))
    if not origin.hostname or origin.username is not None or origin.path not in ("", "/") or origin.query or origin.fragment:
        raise ValueError("Некорректный адрес приложения.")
    if origin.scheme != "https" and not (
        origin.scheme == "http" and origin.hostname in {"localhost", "127.0.0.1", "::1"}
    ):
        raise ValueError("Для внешнего адреса приложения требуется HTTPS.")
    return f"{origin.scheme}://{origin.netloc}"


@sensitive_variables()
def render_mail(template, data):
    if template not in SUBJECTS:
        raise ValueError("Шаблон письма не зарегистрирован.")
    subject = SUBJECTS[template]
    link = data.get("link", "")
    if template in LINK_TEXT and not link:
        raise ValueError("В письме требуется ссылка приложения.")
    if link:
        address = _web_address(link)
        if f"{address.scheme}://{address.netloc}" != public_origin() or not address.path.startswith("/"):
            raise ValueError("В письме допускается только ссылка приложения.")
    message = data.get("message") or LINK_TEXT.get(template) or subject
    if data.get("project_title") and not data.get("message"):
        message = f"{message}. Проект «{data['project_title']}»."
    if data.get("reason"):
        message = f"{message}\nПричина: {data['reason']}"
    context = {"subject": subject, "message": message, "full_name": data.get("full_name", ""), "link": link}
    return MailContent(subject, render_to_string("mail/message.txt", context).strip(),
                       render_to_string("mail/message.html", context).strip())


@sensitive_variables()
def _cipher():
    try:
        return Fernet(os.environ["LR4_MAIL_KEY"].encode("ascii"))
    except (KeyError, ValueError, UnicodeError) as error:
        raise ValueError("Задайте постоянный LR4_MAIL_KEY для писем со ссылками.") from error


@sensitive_variables()
def seal(value):
    return _cipher().encrypt(value.encode("utf-8")).decode("ascii")


@sensitive_variables()
def open_for_delivery(item):
    if not item.is_encrypted:
        return MailContent(item.subject, item.body, item.html_body)
    cipher = _cipher()
    try:
        return MailContent(item.subject, cipher.decrypt(item.body.encode("ascii")).decode("utf-8"),
                           cipher.decrypt(item.html_body.encode("ascii")).decode("utf-8"))
    except InvalidToken as error:
        raise ValueError("Расшифровка письма не удалась.") from error
