from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from modules.accounts.models import UserAccount
from web.registration_views import RegistrationForm


class RegistrationFormTest(TestCase):
    def test_password_consent_email_and_retained_fields(self):
        url = reverse("register")
        fields = {"full_name": "Студент", "email": "student@example.test", "password": "abcd1234", "consent": "on"}
        for password in ("abc1234", "abcdefgh"):
            result = self.client.post(url, {**fields, "password": password})
            self.assertFormError(result.context["form"], "password",
                                 "Пароль должен содержать не меньше восьми символов, включая букву и цифру.")
            self.assertNotContains(result, password, status_code=400)
        self.assertIn("consent", self.client.post(url, {**fields, "consent": ""}).context["form"].errors)
        self.assertIn("email", self.client.post(url, {**fields, "email": "incorrect"}).context["form"].errors)
        self.assertEqual(Client(enforce_csrf_checks=True).post(url, fields).status_code, 403)
        self.assertTrue(RegistrationForm(fields).is_valid())

        UserAccount.objects.create(email="student@example.test", pd_consent_at=timezone.now(), status="active")
        used = self.client.post(url, {**fields, "email": "STUDENT@example.test"})
        self.assertContains(used, "Этот адрес уже зарегистрирован", status_code=400)
        self.assertContains(used, 'value="Студент"', status_code=400)
        self.assertContains(used, 'value="STUDENT@example.test"', status_code=400)
        self.assertNotContains(used, "abcd1234", status_code=400)
