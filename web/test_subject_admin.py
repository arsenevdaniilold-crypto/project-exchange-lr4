from django.conf import settings
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from modules.access.models import Department, DepartmentLevel, Role
from modules.access.repository import assign_role
from modules.accounts.models import UserAccount
from modules.accounts.repository import issue_session
from modules.audit.models import AuditLog
from modules.classes.models import ClassMember, MembershipRole
from modules.moderation.test_storage import create_grade_fixture
from modules.projects.models import Subject


class SubjectAdminTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.student, classroom, cls.project = create_grade_fixture()
        cls.admin = UserAccount.objects.create(pd_consent_at=timezone.now(), status="active")
        cls.teacher = UserAccount.objects.create(pd_consent_at=timezone.now(), status="active")
        cls.faculty_admin = UserAccount.objects.create(pd_consent_at=timezone.now(), status="active")
        faculty = Department.objects.create(name="Факультет", level=DepartmentLevel.FACULTY, parent=classroom.department)
        assign_role(user=cls.admin, role=Role.ADMIN)
        assign_role(user=cls.teacher, role=Role.TEACHER, department=classroom.department)
        assign_role(user=cls.faculty_admin, role=Role.ADMIN, department=faculty)
        ClassMember.objects.create(study_class=classroom, user=cls.student, member_role=MembershipRole.STUDENT)

    def sign_in(self, user):
        client = Client()
        _, token = issue_session(user=user, ip="127.0.0.1")
        client.cookies[settings.SESSION_COOKIE_NAME] = token
        return client

    def test_create_and_rename_appear_in_existing_forms(self):
        url = reverse("subjects_admin")
        admin = self.sign_in(self.admin)
        student = self.sign_in(self.student)
        self.assertEqual(student.get(url).status_code, 403)
        self.assertEqual(self.sign_in(self.teacher).get(url).status_code, 403)
        self.assertEqual(self.sign_in(self.faculty_admin).get(url).status_code, 403)
        self.assertRedirects(admin.post(url, {"name": "Численные методы"}), url)
        self.assertContains(admin.post(url, {"name": "Численные методы"}), "уже есть в справочнике", status_code=400)
        subject = Subject.objects.get(name="Численные методы")
        edit = reverse("subject_editor", args=[subject.pk])
        self.assertContains(admin.post(edit, {"action": "rename", "name": self.project.subject.name}),
                            "уже есть в справочнике", status_code=400)
        self.assertRedirects(admin.post(edit, {"action": "rename", "name": "Прикладная математика"}), url)
        self.assertContains(student.get(reverse("project_upload")), "Прикладная математика")
        self.assertContains(student.get(reverse("project_search")), "Прикладная математика")
        self.assertRedirects(admin.post(edit, {"action": "delete"}), url)
        self.assertFalse(Subject.objects.filter(pk=subject.pk).exists())
        self.assertCountEqual(AuditLog.objects.filter(entity_type="subject", entity_id=subject.pk)
                              .values_list("action", flat=True), ["create", "update", "delete"])

    def test_used_subject_cannot_be_removed(self):
        edit = reverse("subject_editor", args=[self.project.subject_id])
        response = self.sign_in(self.admin).post(edit, {"action": "delete"})
        self.assertContains(response, "Предмет используется в проектах", status_code=400)
        self.assertTrue(Subject.objects.filter(pk=self.project.subject_id).exists())
