"""Приёмочные проверки каркаса TASK-001."""

import importlib

from django.test import SimpleTestCase
from django.urls import reverse


class ScaffoldTests(SimpleTestCase):
    def test_root_returns_server_rendered_html(self):
        response = self.client.get(reverse("home"))

        self.assertEqual(reverse("home"), "/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["Content-Type"], "text/html; charset=utf-8")
        self.assertTemplateUsed(response, "home.html")
        self.assertContains(response, "<h1>Система обмена учебными проектами</h1>", html=True)

    def test_root_uses_base_template_and_local_stylesheet(self):
        response = self.client.get("/")

        self.assertTemplateUsed(response, "base.html")
        self.assertContains(response, 'href="/static/web/site.css"')
        self.assertContains(response, '<html lang="ru">')

    def test_architecture_packages_can_be_imported(self):
        packages = (
            "config",
            "web",
            "modules.accounts",
            "modules.access",
            "modules.classes",
            "modules.projects",
            "modules.moderation",
            "modules.notifications",
            "modules.reports",
            "modules.audit",
            "integrations",
            "integrations.directory",
            "integrations.storage",
            "integrations.mail",
            "scheduler",
        )

        for name in packages:
            with self.subTest(package=name):
                self.assertIsNotNone(importlib.import_module(name).__spec__.submodule_search_locations)
