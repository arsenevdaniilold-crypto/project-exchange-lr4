import os
from time import monotonic
from unittest import TestCase, skipUnless
from unittest.mock import patch
from uuid import UUID

from .ldap import LdapDirectory, directory_from_environment


class DirectoryMappingTest(TestCase):
    def test_reads_ad_guid_in_little_endian_order(self):
        guid = UUID("501b2b25-32d1-4574-b50b-15507b3e36a1")
        adapter = LdapDirectory(server=None, bind_dn="", password="", base="", guid_attribute="objectGUID",
                                department_attribute="department", group_class="group")
        entry = {
            "raw_attributes": {"objectGUID": [guid.bytes_le]},
            "attributes": {"mail": ["student@example.test"], "displayName": ["Student"], "department": ["Chair"]},
        }
        self.assertEqual(adapter._user(entry, ["cn=group,dc=example,dc=test"]).guid, guid)


@skipUnless(os.environ.get("TEST_LOCAL_LDAP") == "1", "Нет локального каталога LDAP")
class LocalDirectoryTest(TestCase):
    def test_lookup_and_group_of_thirty(self):
        directory = directory_from_environment()
        person = directory.find_user("student01@lr4.test").value
        self.assertIsInstance(person.guid, UUID)
        self.assertEqual(person.department, "Test Department")
        self.assertEqual(person.group_dns, ("cn=gr38,dc=lr4,dc=test",))
        missing = directory.find_user("absent@lr4.test")
        self.assertIsNone(missing.value)
        self.assertFalse(missing.unavailable)
        groups = directory.list_groups().value
        self.assertIn("gr38", {group.name for group in groups})
        people = directory.get_group_members(person.group_dns[0]).value
        self.assertEqual(len(people), 30)
        self.assertEqual({student.email for student in people}, {f"student{n:02}@lr4.test" for n in range(1, 31)})
        self.assertEqual(directory.get_group_members("cn=unrecognized,dc=lr4,dc=test").value, [])

    def test_unavailable_directory_fails_inside_two_seconds(self):
        with patch.dict(os.environ, {"LR4_LDAP_URL": "ldap://127.0.0.1:1"}):
            directory = directory_from_environment()
            started = monotonic()
            self.assertTrue(directory.find_user("student01@lr4.test").unavailable)
        self.assertLess(monotonic() - started, 2)
