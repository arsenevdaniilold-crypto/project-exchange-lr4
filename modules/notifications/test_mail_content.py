from unittest.mock import patch

from cryptography.fernet import Fernet
from django.test import TestCase

from .mail_content import SUBJECTS, open_for_delivery, render_mail
from .service import queue_email


class MailContentTests(TestCase):
    @patch.dict("os.environ", {"LR4_PUBLIC_ORIGIN": "https://projects.example.test"})
    def test_known_templates_format_local_links_and_escape_html(self):
        names = {"confirmation", "password_reset", "comment", "like", "grade", "moderation", "block", "admin_alert"}
        self.assertTrue(names <= set(SUBJECTS))
        for name in names:
            data = {"full_name": "Студент", "project_title": "Мой проект", "reason": "<уточните описание>"}
            if name in {"confirmation", "password_reset"}:
                data["link"] = "https://projects.example.test/confirm/#token=sample"
            mail = render_mail(name, data)
            self.assertIn("Студент", mail.text)
            self.assertIn("Мой проект", mail.text)
            self.assertIn("<уточните описание>", mail.text)
            self.assertIn("&lt;уточните описание&gt;", mail.html)
            self.assertNotIn("{{", mail.html)
        with self.assertRaises(ValueError):
            render_mail("unknown", {})
        with self.assertRaises(ValueError):
            render_mail("confirmation", {"link": "https://foreign.example.test/confirm/#token=sample"})
        with self.assertRaises(ValueError):
            render_mail("confirmation", {"link": "https://projects.example.test/\nconfirm/#token=sample"})
        rejected = render_mail("moderation", {"message": "Проект отклонён.", "reason": "Уточните описание."})
        self.assertIn("Уточните описание.", rejected.text)
        self.assertIn("Уточните описание.", rejected.html)

    @patch.dict("os.environ", {"LR4_PUBLIC_ORIGIN": "https://projects.example.test"})
    def test_private_link_is_recoverable_without_plaintext_in_outbox(self):
        link = "https://projects.example.test/register/confirm/#token=test-secret"
        with patch.dict("os.environ", {"LR4_MAIL_KEY": Fernet.generate_key().decode("ascii")}):
            item = queue_email(to_address="student@example.test", template="confirmation", data={"link": link})
            item.refresh_from_db()
            self.assertTrue(item.is_encrypted)
            self.assertNotIn("test-secret", item.body + item.html_body)
            recovered = open_for_delivery(item)
            self.assertIn(link, recovered.text)
            self.assertIn(link, recovered.html)
