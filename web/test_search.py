from uuid import uuid4

from django.conf import settings
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from modules.accounts.repository import issue_session
from modules.moderation.repository import create_grade
from modules.moderation.test_storage import create_grade_fixture
from modules.projects.models import Project, ProjectLike, ProjectStatus, Subject
from modules.projects.moderation_api import change_status


class ProjectSearchTests(TestCase):
    def test_search_only_shows_current_public_subject_paginated(self):
        reader, _, _ = create_grade_fixture()
        author, classroom, project = create_grade_fixture()
        author.full_name = "Закрытое имя автора"
        author.save(update_fields=["full_name"])
        subject_id = project.subject_id

        def create(name, *, subject=subject_id, status=ProjectStatus.PENDING, **overrides):
            return Project.objects.create(
                title=name, author=author, study_class=classroom, subject_id=subject, status=status,
                file_key=uuid4().hex, file_name="test.docx", file_size=20, file_format="docx",
                topic="Тема", description="Описание", **overrides,
            )

        visible = create("Опубликованный из другого класса")
        for index in range(20):
            create(f"Опубликованный {index}", status=ProjectStatus.APPROVED)
        change_status(project_id=visible.pk, moderator_id=author.pk,
                      expected_status=ProjectStatus.PENDING, status=ProjectStatus.APPROVED)
        create_grade(project_id=visible.pk, author_id=reader.pk, value=4, kind="review")
        create_grade(project_id=visible.pk, author_id=author.pk, value=5, kind="teacher")
        ProjectLike.objects.create(project=visible, user=reader)
        create("Ожидающий проект")
        create("Архивный проект", status=ProjectStatus.APPROVED, archived_at=timezone.now())
        create("Другой предмет", subject=Subject.objects.get(name="Математика").pk, status=ProjectStatus.APPROVED)
        removed = create("Снятый проект", status=ProjectStatus.APPROVED)
        change_status(project_id=removed.pk, moderator_id=author.pk, expected_status=ProjectStatus.APPROVED,
                      status=ProjectStatus.WITHDRAWN, reason="Снят для теста")

        url = reverse("project_search")
        self.assertRedirects(self.client.get(url), reverse("sign_in"))
        _, token = issue_session(user=reader, ip="127.0.0.1")
        self.client.cookies[settings.SESSION_COOKIE_NAME] = token
        first = self.client.get(url, {"subject": subject_id})
        second = self.client.get(url, {"subject": subject_id, "page": 2})
        self.assertEqual(len(first.context["entries"]), 20)
        self.assertEqual(len(second.context["entries"]), 1)
        self.assertLess(len(first.content), 300 * 1024)
        self.assertContains(second, "Опубликованный из другого класса")
        self.assertContains(second, "Рейтинг: 4,50")
        self.assertContains(second, "Отметки: 1")
        for hidden in ("Ожидающий проект", "Архивный проект", "Другой предмет", "Снятый проект", author.full_name):
            self.assertNotContains(first, hidden)
            self.assertNotContains(second, hidden)
