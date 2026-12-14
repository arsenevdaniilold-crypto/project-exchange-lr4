from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from modules.accounts.models import UserAccount


class RegistrationFormTest(TestCase):
    def test_password_consent_email_and_retained_fields(self):
        url = reverse("register")
        fields = {"full_name": "Студент", "email": "student@example.test", "password": "abcd1234", "consent": "on"}
        for password in ("abc1234", "abcdefgh"):
            result = self.client.post(url, {**fields, "password": password})
            self.assertContains(result, "не меньше восьми", status_code=400)
            self.assertNotContains(result, password, status_code=400)
        self.assertIn("consent", self.client.post(url, {**fields, "consent": ""}).context["form"].errors)
        self.assertTrue(self.client.post(url, fields).context["form"].is_valid())

        UserAccount.objects.create(email="student@example.test", pd_consent_at=timezone.now(), status="active")
        used = self.client.post(url, {**fields, "email": "STUDENT@example.test"})
        self.assertContains(used, "Этот адрес уже зарегистрирован", status_code=400)
        self.assertContains(used, 'value="Студент"', status_code=400)
        self.assertContains(used, 'value="STUDENT@example.test"', status_code=400)
        self.assertNotContains(used, "abcd1234", status_code=400)
