import os
from unittest import TestCase, skipUnless

import psycopg


@skipUnless(os.environ.get("TEST_RUNTIME_DB") == "1", "Нет локальной роли приложения")
class RuntimeProjectRoleTest(TestCase):
    def test_runtime_cannot_physically_delete_projects(self):
        with psycopg.connect(
            host=os.environ["POSTGRES_HOST"],
            port=os.environ["POSTGRES_PORT"],
            dbname=os.environ["POSTGRES_DB"],
            user="lr4_runtime",
            password=os.environ["LR4_RUNTIME_DB_PASSWORD"],
            autocommit=True,
        ) as db:
            self.assertEqual(db.execute("SELECT current_user").fetchone()[0], "lr4_runtime")
            for privilege in ("SELECT", "INSERT", "UPDATE"):
                self.assertTrue(db.execute("SELECT has_table_privilege('projects.project', %s)", (privilege,)).fetchone()[0])
            for privilege in ("DELETE", "TRUNCATE"):
                self.assertFalse(db.execute("SELECT has_table_privilege('projects.project', %s)", (privilege,)).fetchone()[0])
            with self.assertRaises(psycopg.errors.InsufficientPrivilege):
                db.execute("DELETE FROM projects.project WHERE id = 0")
