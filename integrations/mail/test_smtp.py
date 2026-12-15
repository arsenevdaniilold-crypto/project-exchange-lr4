import json
import os
import socket
from threading import Event, Thread
from time import monotonic
from unittest import TestCase, skipUnless
from unittest.mock import patch
from urllib.request import urlopen
from uuid import uuid4

from .smtp import send_mail


class SmtpTest(TestCase):
    @patch.dict("os.environ", {"LR4_SMTP_HOST": "127.0.0.1", "LR4_SMTP_PORT": "1", "LR4_SMTP_MODE": "plain",
                              "LR4_SMTP_FROM": "system@lr4.test", "LR4_SMTP_USER": ""})
    def test_unavailable_port(self):
        begun = monotonic()
        result = send_mail(to_address="student@lr4.test", subject="Тест", text="Тест")
        self.assertFalse(result.accepted)
        self.assertLess(monotonic() - begun, 10)

    @patch.dict("os.environ", {"LR4_SMTP_HOST": "127.0.0.1", "LR4_SMTP_MODE": "plain",
                              "LR4_SMTP_FROM": "system@lr4.test", "LR4_SMTP_USER": ""})
    def test_silent_server_ends_before_ten_seconds(self):
        release = Event()
        connected = Event()
        with socket.create_server(("127.0.0.1", 0)) as listener:
            listener.settimeout(9)
            port = listener.getsockname()[1]

            def wait_without_banner():
                with listener.accept()[0]:
                    connected.set()
                    release.wait(10)

            thread = Thread(target=wait_without_banner)
            thread.start()
            try:
                with patch.dict("os.environ", {"LR4_SMTP_PORT": str(port)}):
                    begun = monotonic()
                    result = send_mail(to_address="student@lr4.test", subject="Тест", text="Тест")
                    elapsed = monotonic() - begun
            finally:
                release.set()
                thread.join()
        self.assertTrue(connected.is_set())
        self.assertFalse(result.accepted)
        self.assertLess(elapsed, 10)

    @skipUnless(os.environ.get("TEST_LOCAL_SMTP") == "1", "Нет локального Mailpit")
    def test_roundtrip_utf8_multipart(self):
        subject = f"Проверка почты {uuid4().hex}"
        result = send_mail(to_address="student@lr4.test", subject=subject, text="Русский текст",
                           html="<p>Русский текст</p>")
        self.assertTrue(result.accepted, result.reason)
        url = os.environ["LR4_MAIL_UI"]
        with urlopen(f"{url}/api/v1/messages", timeout=3) as response:
            messages = json.load(response)["messages"]
        identifier = next(message["ID"] for message in messages if message["Subject"] == subject)
        with urlopen(f"{url}/api/v1/message/{identifier}", timeout=3) as response:
            item = json.load(response)
        self.assertIn("Русский текст", item["Text"])
        self.assertIn("<p>Русский текст</p>", item["HTML"])
