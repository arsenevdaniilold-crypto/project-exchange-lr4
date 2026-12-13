from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, connection, transaction
from django.test import TestCase
from django.utils import timezone

from modules.access.models import Department, DepartmentLevel, Role
from modules.access.repository import assign_role
from modules.accounts.models import UserAccount

from . import service
from .models import ClassMember, MembershipRole, StudyClass


class ClassMembershipTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        root = Department.objects.get(level=DepartmentLevel.UNIVERSITY)
        department = Department.objects.create(name="Факультет", level=DepartmentLevel.FACULTY, parent=root)
        cls.teacher = UserAccount.objects.create(pd_consent_at=timezone.now(), status="active")
        cls.student = UserAccount.objects.create(pd_consent_at=timezone.now(), status="active")
        cls.role = assign_role(user=cls.teacher, role=Role.TEACHER, department=department)
        cls.first = StudyClass.objects.create(name="Класс А", department=department, created_by=cls.teacher)
        cls.second = StudyClass.objects.create(name="Класс Б", department=department, created_by=cls.teacher)

    def test_tables_and_distinct_memberships(self):
        with connection.cursor() as cursor:
            cursor.execute("SELECT tablename FROM pg_tables WHERE schemaname = 'classes'")
            self.assertEqual({row[0] for row in cursor.fetchall()}, {"study_class", "class_member", "class_material"})
        service.add_member(class_id=self.first.pk, user_id=self.teacher.pk, member_role=MembershipRole.STUDENT)
        service.add_member(class_id=self.second.pk, user_id=self.teacher.pk, member_role=MembershipRole.TEACHER)
        self.assertTrue(service.is_student_of(self.teacher.pk, self.first.pk))
        self.assertFalse(service.is_teacher_of(self.teacher.pk, self.first.pk))
        self.assertTrue(service.is_teacher_of(self.teacher.pk, self.second.pk))
        self.assertFalse(service.is_student_of(self.teacher.pk, self.second.pk))
        self.assertEqual(list(service.get_classes_of(self.teacher.pk).values_list("study_class_id", flat=True)),
                         [self.first.pk, self.second.pk])
        with self.assertRaises(IntegrityError), transaction.atomic():
            service.add_member(class_id=self.first.pk, user_id=self.teacher.pk, member_role=MembershipRole.TEACHER)

    def test_teacher_membership_requires_system_role(self):
        with self.assertRaises(PermissionDenied):
            service.add_member(class_id=self.first.pk, user_id=self.student.pk, member_role=MembershipRole.TEACHER)
        service.add_member(class_id=self.first.pk, user_id=self.teacher.pk, member_role=MembershipRole.TEACHER)
        self.role.delete()
        self.assertFalse(service.is_teacher_of(self.teacher.pk, self.first.pk))

    def test_assignment_uses_the_department_saved_in_the_database(self):
        root = Department.objects.get(level=DepartmentLevel.UNIVERSITY)
        foreign = Department.objects.create(name="Другой факультет", level=DepartmentLevel.FACULTY, parent=root)
        StudyClass.objects.filter(pk=self.first.pk).update(department=foreign)
        self.assertNotEqual(self.first.department_id, foreign.pk)
        with self.assertRaises(PermissionDenied):
            service.add_member(class_id=self.first.pk, user_id=self.teacher.pk, member_role=MembershipRole.TEACHER)
        self.assertFalse(ClassMember.objects.filter(study_class=self.first, user=self.teacher).exists())
