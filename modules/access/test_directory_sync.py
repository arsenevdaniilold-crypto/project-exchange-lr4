from unittest.mock import patch
from uuid import uuid4

from django.test import TestCase
from django.utils import timezone

from integrations.directory.ldap import DirectoryGroup, DirectoryResult, DirectoryUnavailable, DirectoryUser
from modules.accounts.models import UserAccount
from modules.audit.models import ErrorLog

from .directory_sync import sync_groups
from .models import Department, StudyGroup


class SyncTest(TestCase):
    def setUp(self):
        root = Department.objects.get(level="university")
        faculty = Department.objects.create(name="Faculty", level="faculty", parent=root)
        self.chair = Department.objects.create(name="Chair", level="chair", parent=faculty)
        self.old = StudyGroup.objects.create(name="Old", ad_dn="cn=old", department=self.chair)
        self.person = UserAccount.objects.create(group_id=self.old.pk, status="active", ad_guid=uuid4(),
                                                 pd_consent_at=timezone.now(), department_id=self.chair.pk)

    @patch("modules.access.directory_sync.directory_from_environment")
    def test_move_and_failed_partial_snapshot(self, adapter):
        directory = adapter.return_value
        directory.list_groups.return_value = DirectoryResult([DirectoryGroup("cn=old", "Old"),
                                                               DirectoryGroup("cn=new", "New")])
        directory.get_group_members.side_effect = [DirectoryResult([]), DirectoryResult(unavailable=True)]
        with self.assertRaises(DirectoryUnavailable):
            sync_groups()
        self.assertTrue(ErrorLog.objects.filter(source="directory").exists())
        self.person.refresh_from_db()
        self.assertEqual(self.person.group_id, self.old.pk)
        member = DirectoryUser(self.person.ad_guid, "user@example.test", "Name", "Chair", ("cn=new",))
        directory.get_group_members.side_effect = [DirectoryResult([]), DirectoryResult([member])]
        self.assertEqual(sync_groups(), 1)
        self.person.refresh_from_db()
        self.assertEqual(self.person.group_id, StudyGroup.objects.get(name="New").pk)
        self.assertEqual(UserAccount.objects.count(), 1)
