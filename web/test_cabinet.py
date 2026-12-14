from django.conf import settings
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from modules.accounts.repository import issue_session
from modules.moderation.repository import create_grade
from modules.moderation.test_storage import create_grade_fixture
from modules.projects.models import Comment, Project, ProjectLike, ProjectStatus


class CabinetProjectsTest(TestCase):
    def test_only_owned_active_projects_use_latest_status(self):
        author, _, own = create_grade_fixture()
        other, _, foreign = create_grade_fixture()
        foreign.title = "Чужой проект"
        foreign.save(update_fields=["title"])
        _, token = issue_session(user=author, ip="127.0.0.1")
        self.client.cookies[settings.SESSION_COOKIE_NAME] = token
        url = reverse("cabinet")
        self.assertContains(self.client.get(url), "Ожидает модерации")

        Project.objects.filter(pk=own.pk).update(status=ProjectStatus.APPROVED, rating="4.00")
        own_feedback = Comment.objects.create(project=own, author=other, body="Закрытый мой отзыв", is_grade_feedback=True)
        foreign_feedback = Comment.objects.create(project=foreign, author=author, body="Закрытый чужой отзыв",
                                                 is_grade_feedback=True)
        create_grade(project_id=own.pk, author_id=other.pk, value=4, kind="teacher", comment_id=own_feedback.pk)
        create_grade(project_id=foreign.pk, author_id=author.pk, value=5, kind="teacher", comment_id=foreign_feedback.pk)
        Comment.objects.create(project=own, author=other, body="Обычный комментарий")
        ProjectLike.objects.create(project=own, user=other)
        Comment.objects.create(project=foreign, author=author, body="Мой комментарий")
        ProjectLike.objects.create(project=foreign, user=author)

        result = self.client.get(url)
        self.assertContains(result, "Закрытый мой отзыв")
        self.assertContains(result, "4 из 5")
        self.assertContains(result, "Рейтинг: 4,00 · Комментарии: 1 · Отметки: 1")
        self.assertNotContains(result, "Чужой проект")
        self.assertNotContains(result, "Закрытый чужой отзыв")
        self.assertNotContains(result, "Ожидает модерации")
        self.assertEqual(result.context["activity"], {"projects": 1, "comments": 1, "likes": 1})

        Project.objects.filter(pk=own.pk).update(status=ProjectStatus.WITHDRAWN, status_reason="Снято по запросу.")
        changed = self.client.get(url)
        self.assertContains(changed, "Снят с публикации")
        self.assertContains(changed, "Снято по запросу.")
        self.assertNotContains(changed, "Одобрен")
        Project.objects.filter(pk=own.pk).update(archived_at=timezone.now(), status=ProjectStatus.APPROVED)
        Project.objects.filter(pk=foreign.pk).update(archived_at=timezone.now())
        archived = self.client.get(url)
        self.assertContains(archived, "У вас пока нет проектов.")
        self.assertNotContains(archived, "Закрытый мой отзыв")
        self.assertEqual(archived.context["activity"], {"projects": 0, "comments": 0, "likes": 0})
