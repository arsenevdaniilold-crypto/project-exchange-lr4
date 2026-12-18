from django.conf import settings
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from modules.access.models import Role, Department, UserRole
from modules.access.repository import assign_role
from modules.access.role_admin import grant, revoke
from modules.accounts.models import UserAccount
from modules.accounts.repository import issue_session, record_login
from modules.audit.models import AuditLog, ErrorLog
from modules.classes.models import ClassMember
from modules.moderation.grading import grade_project
from modules.moderation.models import Grade
from modules.moderation.test_storage import create_grade_fixture
from modules.projects import editing


class JournalTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.author, classroom, cls.project = create_grade_fixture()
        cls.dept = Department.objects.create(name="Факультет", parent=classroom.department, level="faculty")
        classroom.department = cls.dept
        classroom.save(update_fields=["department"])
        cls.project.status = "approved"
        cls.project.save(update_fields=["status"])
        cls.admin, cls.local, cls.teacher, cls.moderator = [
            UserAccount.objects.create(status="active", pd_consent_at=timezone.now(), department_id=cls.dept.pk)
            for _ in range(4)
        ]
        assign_role(user=cls.admin, role=Role.ADMIN)
        assign_role(user=cls.local, role=Role.ADMIN, department=cls.dept)
        assign_role(user=cls.teacher, role=Role.TEACHER)
        assign_role(user=cls.moderator, role=Role.MODERATOR)
        ClassMember.objects.create(study_class=classroom, user=cls.teacher, member_role="teacher")

    def signed_in(self, user):
        client = Client()
        _, token = issue_session(user=user, ip="127.0.0.1")
        client.cookies[settings.SESSION_COOKIE_NAME] = token
        return client

    def test_local_journal_checks_target_even_for_local_teacher(self):
        from modules.audit.browse import journal

        for kind, field, target in [
            ("grade", "project_id", self.project.pk),
            ("comment", "project_id", self.project.pk),
            ("class_material", "class_id", self.project.study_class_id),
        ]:
            for key in ["old_value", "new_value"]:
                for value in [target, target + 1000]:
                    event = AuditLog.objects.create(user=self.teacher, entity_type=kind, entity_id=1,
                                                    action="update", **{key: {field: value}})
                    visible = journal(self.local.pk, "actions").filter(pk=event.pk).exists()
                    self.assertEqual(visible, value == target)
                    self.assertTrue(journal(self.admin.pk, "actions").filter(pk=event.pk).exists())

    def test_journal_filters_and_grade_rollback(self):
        for score in (3, 5):
            grade_project(teacher_id=self.teacher.pk, project_id=self.project.pk, value=score, feedback="Работа")
        entry = AuditLog.objects.get(entity_type="grade", action="update")
        rollback = reverse("rollback", args=[entry.pk])
        for person in (self.teacher, self.author, self.moderator):
            client = self.signed_in(person)
            for route in ("action_log", "login_log", "error_log"):
                self.assertEqual(client.get(reverse(route)).status_code, 403)
            self.assertEqual(client.post(rollback).status_code, 403)
        local = self.signed_in(self.local)
        response = local.get(reverse("action_log"), {"event": "update", "user_id": self.teacher.pk,
                                                      "start": timezone.localdate().isoformat()})
        self.assertContains(response, "Оценка — 3")
        self.assertContains(response, "Оценка — 5")
        self.assertRedirects(local.post(rollback), reverse("action_log"))
        self.project.refresh_from_db()
        self.assertEqual(Grade.objects.get().value, 3)
        self.assertEqual(self.project.rating, 3)
        self.assertEqual(AuditLog.objects.get(action="rollback").new_value["source_log_id"], entry.pk)
        self.assertContains(local.post(rollback), "объект уже менялся", status_code=409)

    def test_visible_users_and_pagination(self):
        local = self.signed_in(self.local)
        record_login(user=self.author, ip="10.0.0.1", success=False)
        for _ in range(21):
            record_login(user=self.teacher, ip="10.0.0.2", success=True)
        page = local.get(reverse("login_log"))
        self.assertContains(page, "10.0.0.2", count=20)
        self.assertNotContains(local.get(reverse("login_log"), {"page": 2}), "10.0.0.1")
        ErrorLog.objects.create(user=self.teacher, source="storage", description="Ошибка хранилища")
        self.assertContains(local.get(reverse("error_log")), "Ошибка хранилища")

    def test_project_and_role_restore(self):
        admin = self.signed_in(self.admin)
        args = {"project_id": self.project.pk, "user_id": self.admin.pk, "duration_minutes": 30}
        editing.acquire_lock(**args)
        self.project.refresh_from_db()
        editing.finish_edit(**args, lock_key=str(self.project.lock_token), changes={
            "subject_id": self.project.subject_id, "title": "Изменение", "topic": "Тема", "description": "Описание",
        })
        edit = AuditLog.objects.get(entity_type="project")
        self.assertRedirects(admin.post(reverse("rollback", args=[edit.pk])), reverse("action_log"))
        self.project.refresh_from_db()
        self.assertEqual(self.project.title, "Проект")
        grant(admin_id=self.admin.pk, user_id=self.teacher.pk, role=Role.MANAGER, department_id=self.dept.pk)
        role = UserRole.objects.get(user=self.teacher, role=Role.MANAGER)
        revoke(admin_id=self.admin.pk, user_id=self.teacher.pk, assignment_id=role.pk)
        removal = AuditLog.objects.get(entity_type="role", action="delete")
        self.assertRedirects(admin.post(reverse("rollback", args=[removal.pk])), reverse("action_log"))
        self.assertTrue(UserRole.objects.filter(user=self.teacher, role=Role.MANAGER).exists())
