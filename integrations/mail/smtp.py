"""Почтовый адаптер SMTP."""

import os
import io
import socket
import smtplib
import ssl
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from email.message import EmailMessage
from html import escape
from threading import BoundedSemaphore
from time import monotonic

from django.views.decorators.debug import sensitive_variables


@dataclass(frozen=True)
class SendResult:
    accepted: bool
    reason: str = ""


_dns_workers = ThreadPoolExecutor(max_workers=4, thread_name_prefix="lr4-smtp-dns")
_dns_slots = BoundedSemaphore(4)


class DeadlineReader(io.RawIOBase):
    def __init__(self, client):
        self.client = client

    def readable(self):
        return True

    def readinto(self, buffer):
        self.client._apply_timeout()
        return self.client.sock.recv_into(buffer)


class DeadlineMixin:
    def __init__(self, host, port, **kwargs):
        self.deadline = monotonic() + 8
        super().__init__(host, port, timeout=8, local_hostname="localhost", **kwargs)

    def _remaining(self):
        remaining = self.deadline - monotonic()
        if remaining <= 0:
            raise TimeoutError
        return remaining

    def _apply_timeout(self):
        if self.sock is not None:
            self.sock.settimeout(self._remaining())

    def _get_socket(self, host, port, timeout):
        if not _dns_slots.acquire(blocking=False):
            raise TimeoutError
        try:
            lookup = _dns_workers.submit(socket.getaddrinfo, host, port, 0, socket.SOCK_STREAM)
        except RuntimeError as error:
            _dns_slots.release()
            raise OSError("DNS недоступен") from error
        lookup.add_done_callback(lambda _: _dns_slots.release())
        addresses = lookup.result(timeout=self._remaining())
        for family, kind, protocol, _, address in addresses:
            sock = socket.socket(family, kind, protocol)
            try:
                sock.settimeout(self._remaining())
                sock.connect(address)
                return sock
            except OSError:
                sock.close()
        raise OSError("SMTP недоступен")

    def send(self, data):
        self._apply_timeout()
        return super().send(data)

    def getreply(self):
        self._apply_timeout()
        if self.file is None and self.sock is not None:
            self.file = io.BufferedReader(DeadlineReader(self))
        return super().getreply()


class DeadlineSMTP(DeadlineMixin, smtplib.SMTP):
    pass


class DeadlineSMTPSSL(DeadlineMixin, smtplib.SMTP_SSL):
    def _get_socket(self, host, port, timeout):
        sock = super()._get_socket(host, port, timeout)
        try:
            sock.settimeout(self._remaining())
            return self.context.wrap_socket(sock, server_hostname=host)
        except OSError:
            sock.close()
            raise


@sensitive_variables()
def send_mail(*, to_address, subject, text, html="", message_id=None):
    connection = None
    try:
        host = os.environ["LR4_SMTP_HOST"]
        mode = os.environ.get("LR4_SMTP_MODE", "starttls")
        if not host or mode not in {"plain", "starttls", "tls"}:
            raise ValueError
        if mode == "plain" and host not in {"127.0.0.1", "::1", "localhost"}:
            raise ValueError
        port = int(os.environ.get("LR4_SMTP_PORT", "465" if mode == "tls" else "587"))
        message = EmailMessage()
        message["From"] = os.environ["LR4_SMTP_FROM"]
        message["To"] = to_address
        message["Subject"] = subject
        if message_id:
            message["Message-ID"] = message_id
        message.set_content(text, charset="utf-8")
        message.add_alternative(html or f"<pre>{escape(text)}</pre>", subtype="html", charset="utf-8")
        if mode == "tls":
            connection = DeadlineSMTPSSL(host, port, context=ssl.create_default_context())
        else:
            connection = DeadlineSMTP(host, port)
            if mode == "starttls":
                connection.starttls(context=ssl.create_default_context())
        username = os.environ.get("LR4_SMTP_USER")
        if username:
            connection.login(username, os.environ["LR4_SMTP_PASSWORD"])
        refused = connection.send_message(message)
        if refused:
            return SendResult(False, "Почтовый сервер отклонил адрес.")
        return SendResult(True)
    except smtplib.SMTPRecipientsRefused:
        return SendResult(False, "Почтовый сервер отклонил адрес.")
    except smtplib.SMTPAuthenticationError:
        return SendResult(False, "Почтовый сервер отклонил авторизацию.")
    except (KeyError, ValueError):
        return SendResult(False, "Проверьте параметры SMTP и адрес письма.")
    except (OSError, smtplib.SMTPException):
        return SendResult(False, "Почтовый сервис недоступен.")
    finally:
        if connection is not None:
            try:
                connection.close()
            except OSError:
                pass
