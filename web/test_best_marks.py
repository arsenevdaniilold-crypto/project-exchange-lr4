from datetime import timedelta
from unittest.mock import patch

from cryptography.fernet import Fernet
from django.conf import settings
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from modules.access.models import Department, DepartmentLevel, Role
from modules.access.repository import assign_role
from modules.accounts.models import EmailToken, UserAccount
from modules.accounts.repository import issue_session
from modules.audit.models import AuditLog
from modules.moderation.models import GradeKind
from modules.moderation.rating import recalculate_rating
from modules.moderation.repository import create_grade, get_setting
from modules.moderation.test_storage import create_grade_fixture
from modules.projects.models import BestMark, ProjectStatus
from web.registration_views import queue_confirmation


class BestMarkTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner, classroom, cls.project = create_grade_fixture()
        cls.project.status = ProjectStatus.APPROVED
        cls.project.title = "Работа для каталога"
        cls.project.save(update_fields=["status", "title"])
        cls.owner.email = "student@example.test"
        cls.owner.save(update_fields=["email"])
        cls.admin, cls.moderator, cls.scoped_admin = [
            UserAccount.objects.create(pd_consent_at=timezone.now(), status="active") for _ in range(3)
        ]
        assign_role(user=cls.admin, role=Role.ADMIN)
        assign_role(user=cls.moderator, role=Role.MODERATOR, department=classroom.department)
        faculty = Department.objects.create(name="Другой факультет", level=DepartmentLevel.FACULTY,
                                            parent=classroom.department)
        assign_role(user=cls.scoped_admin, role=Role.ADMIN, department=faculty)

    def sign_in(self, user):
        client = Client()
        _, token = issue_session(user=user, ip="127.0.0.1")
        client.cookies[settings.SESSION_COOKIE_NAME] = token
        return client

    def test_manual_and_automatic_routes_to_catalog(self):
        moderator = self.sign_in(self.moderator)
        catalog = reverse("project_catalog")
        route = reverse("moderation_best_mark", args=[self.project.pk])
        self.assertNotContains(moderator.get(catalog), self.project.title)
        self.assertEqual(self.sign_in(self.scoped_admin).post(route, {"action": "mark"}).status_code, 403)
        self.assertEqual(moderator.post(route, {"action": "mark"}).status_code, 302)
        self.assertContains(moderator.get(catalog), self.project.title)
        self.assertEqual(moderator.post(route, {"action": "unmark"}).status_code, 302)
        self.assertNotContains(moderator.get(catalog), self.project.title)
        create_grade(project_id=self.project.pk, author_id=self.admin.pk, value=5, kind=GradeKind.TEACHER)
        recalculate_rating(self.project.pk)
        self.assertNotContains(moderator.get(catalog), self.project.title)
        create_grade(project_id=self.project.pk, author_id=self.moderator.pk, value=4, kind=GradeKind.REVIEW)
        recalculate_rating(self.project.pk)
        self.project.refresh_from_db()
        self.assertEqual(self.project.best_mark, BestMark.AUTO)
        self.assertContains(moderator.get(catalog), self.project.title)

    def test_settings_validate_and_apply_to_subsequent_ratings_and_tokens(self):
        route = reverse("system_settings")
        admin = self.sign_in(self.admin)
        self.assertEqual(self.sign_in(self.scoped_admin).get(route).status_code, 403)
        self.assertContains(admin.get(route), "Минимальное число оценок")
        fields = {"catalog_min_rating": "5.00", "catalog_min_grades": 2, "project_lock_minutes": 10,
                  "email_token_hours": 3}
        for key, invalid in {"catalog_min_rating": "5.01", "project_lock_minutes": 0, "email_token_hours": -1}.items():
            self.assertContains(admin.post(route, {**fields, key: invalid}), "Сохранить настройки", status_code=400)
        self.assertEqual(get_setting("catalog_min_rating"), "4.50")
        self.assertRedirects(admin.post(route, fields), route)
        self.assertEqual(AuditLog.objects.filter(entity_type="system_setting", user=self.admin).count(), 3)
        self.assertEqual(get_setting("project_lock_minutes"), "10")
        now = timezone.now()
        with patch.dict("os.environ", {"LR4_MAIL_KEY": Fernet.generate_key().decode("ascii")}):
            queue_confirmation(self.owner, now)
        self.assertEqual(EmailToken.objects.get(user=self.owner).expires_at, now + timedelta(hours=3))

        for user, value in ((self.admin, 5), (self.moderator, 4)):
            create_grade(project_id=self.project.pk, author_id=user.pk, value=value, kind=GradeKind.REVIEW)
        recalculate_rating(self.project.pk)
        self.project.refresh_from_db()
        self.assertIsNone(self.project.best_mark)
        moderator = self.sign_in(self.moderator)
        moderator.post(reverse("moderation_best_mark", args=[self.project.pk]), {"action": "mark"})
        recalculate_rating(self.project.pk)
        self.project.refresh_from_db()
        self.assertEqual(self.project.best_mark, BestMark.MODERATOR)
