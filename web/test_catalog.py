from django.conf import settings
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from modules.accounts.repository import issue_session
from modules.classes.models import ClassMember, MembershipRole
from modules.moderation.test_storage import create_grade_fixture
from modules.projects.models import BestMark, Project, ProjectStatus, Subject
from modules.projects.moderation_api import change_status, set_best_mark


class ProjectCatalogTest(TestCase):
    def test_only_active_marked_published_projects_in_catalog(self):
        reader, reader_class, _ = create_grade_fixture()
        ClassMember.objects.create(study_class=reader_class, user=reader, member_role=MembershipRole.STUDENT)
        owner, _, project = create_grade_fixture()
        project.title = "Отмеченная работа"
        project.save(update_fields=["title"])
        url = reverse("project_catalog")
        self.assertRedirects(self.client.get(url), reverse("sign_in"))
        _, token = issue_session(user=reader, ip="127.0.0.1")
        self.client.cookies[settings.SESSION_COOKIE_NAME] = token
        change_status(project_id=project.pk, expected_status=ProjectStatus.PENDING,
                      status=ProjectStatus.APPROVED, moderator_id=owner.pk)
        self.assertNotContains(self.client.get(url), project.title)
        set_best_mark(project.pk, BestMark.MODERATOR)
        self.assertContains(self.client.get(url, {"subject": project.subject_id}), project.title)
        other = Subject.objects.get(name="Математика")
        self.assertNotContains(self.client.get(url, {"subject": other.pk}), project.title)
        change_status(project_id=project.pk, expected_status=ProjectStatus.APPROVED,
                      status=ProjectStatus.WITHDRAWN, moderator_id=owner.pk, reason="Снято")
        self.assertNotContains(self.client.get(url), project.title)
        Project.objects.filter(pk=project.pk).update(status=ProjectStatus.APPROVED, archived_at=timezone.now())
        self.assertNotContains(self.client.get(url), project.title)
