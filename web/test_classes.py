from unittest.mock import patch

from django.conf import settings
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from modules.access.models import Department, DepartmentLevel, Role, StudyGroup
from modules.access.repository import assign_role
from modules.accounts.models import UserAccount
from modules.accounts.repository import issue_session
from modules.audit.models import AuditLog
from modules.audit.service import record
from modules.classes.models import ClassMember, MembershipRole


class ClassPageTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        root = Department.objects.get(level=DepartmentLevel.UNIVERSITY)
        faculty = Department.objects.create(name="Факультет", level=DepartmentLevel.FACULTY, parent=root)
        cls.faculty = faculty
        cls.chair = Department.objects.create(name="Кафедра", level=DepartmentLevel.CHAIR, parent=faculty)
        other_chair = Department.objects.create(name="Соседняя кафедра", level=DepartmentLevel.CHAIR, parent=faculty)
        outside = Department.objects.create(name="Другой факультет", level=DepartmentLevel.FACULTY, parent=root)
        cls.group = StudyGroup.objects.create(name="Группа А", ad_dn="CN=GroupA,DC=example,DC=test", department=cls.chair)
        cls.teacher = UserAccount.objects.create(pd_consent_at=timezone.now(), status="active", department_id=cls.chair.pk)
        assign_role(user=cls.teacher, role=Role.TEACHER, department=faculty)
        cls.admin = UserAccount.objects.create(pd_consent_at=timezone.now(), status="active")
        assign_role(user=cls.admin, role=Role.ADMIN, department=faculty)
        cls.other_admin = UserAccount.objects.create(pd_consent_at=timezone.now(), status="active")
        assign_role(user=cls.other_admin, role=Role.ADMIN, department=outside)
        cls.staff = UserAccount.objects.create(email="staff@example.test", pd_consent_at=timezone.now(),
                                               status="active", department_id=cls.chair.pk)
        UserAccount.objects.create(email="blocked@example.test", pd_consent_at=timezone.now(), status="blocked",
                                   group_id=cls.group.pk, department_id=cls.chair.pk)
        UserAccount.objects.create(email="outside@example.test", pd_consent_at=timezone.now(), status="active",
                                   group_id=cls.group.pk, department_id=outside.pk)
        cls.inconsistent = UserAccount.objects.create(
            email="otherchair@example.test", pd_consent_at=timezone.now(), status="active",
            group_id=cls.group.pk, department_id=other_chair.pk,
        )
        cls.students = UserAccount.objects.bulk_create([
            UserAccount(
                email=f"student{number}@example.test", full_name=f"Студент {number}",
                pd_consent_at=timezone.now(), status="active", group_id=cls.group.pk, department_id=cls.chair.pk,
            )
            for number in range(30)
        ])

    def signed_in(self, user):
        _, token = issue_session(user=user, ip="127.0.0.1")
        client = Client()
        client.cookies[settings.SESSION_COOKIE_NAME] = token
        return client

    def test_create_add_group_exclude_student_and_hide_contacts(self):
        teacher = self.signed_in(self.teacher)
        result = teacher.post(reverse("class_create"), {"name": "Проектный класс", "department": self.chair.pk})
        self.assertEqual(result.status_code, 302)
        detail = result.headers["Location"]
        added = teacher.post(detail, {"action": "group", "group-group": self.group.pk})
        self.assertContains(added, "Добавлено студентов: 30.")
        self.assertContains(added, self.students[0].email)
        self.assertSetEqual(
            set(ClassMember.objects.filter(member_role=MembershipRole.STUDENT).values_list("user_id", flat=True)),
            {student.pk for student in self.students},
        )
        self.assertEqual(AuditLog.objects.filter(entity_type="class_member", action="create").count(), 30)
        repeated = teacher.post(detail, {"action": "group", "group-group": self.group.pk})
        self.assertContains(repeated, "Добавлено студентов: 0.")
        student = self.signed_in(self.students[0])
        self.assertEqual(student.post(reverse("class_create"), {"name": "Запрет", "department": self.chair.pk}).status_code, 403)
        self.assertNotContains(student.get(detail), self.students[1].email)
        self.assertContains(self.signed_in(self.admin).get(detail), self.students[1].email)
        self.assertEqual(self.signed_in(self.other_admin).get(detail).status_code, 403)
        self.assertEqual(student.post(detail, {"action": "group", "group-group": self.group.pk}).status_code, 403)
        teacher.post(detail, {"action": "remove", "student_id": self.students[0].pk})
        self.assertEqual(student.get(detail).status_code, 403)
        self.assertEqual(AuditLog.objects.filter(entity_type="class_member", action="delete").count(), 1)

    def test_add_one_by_email(self):
        teacher = self.signed_in(self.teacher)
        created = teacher.post(reverse("class_create"), {"name": "Класс Б", "department": self.chair.pk})
        detail = created.headers["Location"]
        add = teacher.post(detail, {"action": "student", "student-email": self.students[0].email})
        self.assertContains(add, "Добавлено студентов: 1.")
        self.assertEqual(ClassMember.objects.filter(member_role=MembershipRole.STUDENT).count(), 1)
        refused = teacher.post(detail, {"action": "student", "student-email": self.staff.email})
        self.assertEqual(refused.status_code, 400)
        self.assertEqual(ClassMember.objects.filter(member_role=MembershipRole.STUDENT).count(), 1)

    def test_refuses_a_profile_with_a_group_from_a_different_chair(self):
        teacher = self.signed_in(self.teacher)
        created = teacher.post(reverse("class_create"), {"name": "Класс факультета", "department": self.faculty.pk})
        detail = created.headers["Location"]
        response = teacher.post(detail, {"action": "student", "student-email": self.inconsistent.email})
        self.assertEqual(response.status_code, 400)
        self.assertFalse(ClassMember.objects.filter(user=self.inconsistent).exists())

    def test_enrollment_rolls_back_when_audit_fails(self):
        teacher = self.signed_in(self.teacher)
        created = teacher.post(reverse("class_create"), {"name": "Класс В", "department": self.chair.pk})
        def fail_second_record(**data):
            if AuditLog.objects.filter(entity_type="class_member").exists():
                raise RuntimeError("test audit failure")
            return record(**data)

        with patch("modules.classes.management_service.record", side_effect=fail_second_record):
            with self.assertRaises(RuntimeError):
                teacher.post(created.headers["Location"], {"action": "group", "group-group": self.group.pk})
        self.assertFalse(ClassMember.objects.filter(member_role=MembershipRole.STUDENT).exists())
        self.assertFalse(AuditLog.objects.filter(entity_type="class_member").exists())
