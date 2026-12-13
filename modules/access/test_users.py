from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from modules.accounts.models import UserAccount

from . import users
from .models import Department, DepartmentLevel, Role, StudyGroup
from .repository import assign_role


class DirectoryDataTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        root = Department.objects.get(level=DepartmentLevel.UNIVERSITY)
        cls.faculty = Department.objects.create(name="Факультет A", level=DepartmentLevel.FACULTY, parent=root)
        other = Department.objects.create(name="Факультет Б", level=DepartmentLevel.FACULTY, parent=root)
        cls.chair = Department.objects.create(name="Кафедра A", level=DepartmentLevel.CHAIR, parent=cls.faculty)
        other_chair = Department.objects.create(name="Кафедра Б", level=DepartmentLevel.CHAIR, parent=other)
        cls.group = StudyGroup.objects.create(name="Группа A", ad_dn="CN=GroupA,DC=example,DC=test", department=cls.chair)
        cls.other_group = StudyGroup.objects.create(name="Группа Б", ad_dn="CN=GroupB,DC=example,DC=test", department=other_chair)
        cls.worker_ids = []
        for index, department in enumerate((cls.faculty, cls.chair, other, cls.faculty)):
            account = UserAccount.objects.create(
                email=f"person{index}@example.test",
                pd_consent_at=timezone.now(),
                status="blocked" if index == 3 else "active",
                group_id=cls.group.pk if index < 2 else cls.other_group.pk,
            )
            cls.worker_ids.append(account.pk)
            assign_role(user=account, role=Role.MODERATOR, department=department)

    def test_group_lookup_and_local_members(self):
        stored = users.find_group_and_department(["CN=Unused,DC=example,DC=test", self.group.ad_dn.lower()])
        self.assertEqual(stored["department_id"], self.chair.pk)
        self.assertIsNone(users.find_group_and_department([self.group.ad_dn, self.other_group.ad_dn]))
        self.assertIsNone(users.find_group_and_department([]))
        members = users.get_group_members(self.group.pk)
        self.assertEqual({row["id"] for row in members}, set(self.worker_ids[:2]))
        self.assertEqual(set(members[0]), {"id", "email", "full_name", "status", "department_id", "group_id"})
        with self.assertRaises(IntegrityError), transaction.atomic():
            StudyGroup.objects.create(name="Дубликат", ad_dn=self.group.ad_dn.lower(), department=self.chair)

    def test_roles_cover_ancestors_and_return_only_active_accounts(self):
        members = users.get_users_with_role(Role.MODERATOR, self.chair.pk)
        self.assertEqual({row["id"] for row in members}, set(self.worker_ids[:2]))
        self.assertEqual(users.get_users_with_role(Role.MODERATOR, None), [])
        self.assertEqual(users.get_users_with_role(Role.MODERATOR, 99999), [])

    def test_department_subtree(self):
        tree = users.get_department_tree(self.faculty.pk)
        self.assertEqual({entry["id"] for entry in tree}, {self.faculty.pk, self.chair.pk})
        self.assertEqual(users.get_department_tree(None), [])
