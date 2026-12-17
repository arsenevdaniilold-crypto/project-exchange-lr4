import os
from unittest import TestCase, skipUnless

import psycopg


@skipUnless(os.environ.get("TEST_RUNTIME_DB") == "1", "Нет локальной роли приложения")
class RuntimeRoleTest(TestCase):
    def test_application_role_has_effective_limits(self):
        parameters = {
            "host": os.environ["POSTGRES_HOST"],
            "port": os.environ["POSTGRES_PORT"],
            "dbname": os.environ["POSTGRES_DB"],
            "user": "lr4_runtime",
            "password": os.environ["LR4_RUNTIME_DB_PASSWORD"],
        }
        cases = [
            ("public.django_migrations", "SELECT", "INSERT, UPDATE, DELETE, TRUNCATE"),
            ("accounts.login_log", "SELECT, INSERT", "UPDATE, DELETE, TRUNCATE"),
            ("accounts.profile_name_revision", "SELECT, INSERT, DELETE", "UPDATE, TRUNCATE"),
            ("audit.audit_log", "SELECT, INSERT", "UPDATE, DELETE, TRUNCATE"),
            ("projects.project_revision", "SELECT, INSERT", "UPDATE, DELETE, TRUNCATE"),
        ]
        with psycopg.connect(**parameters, autocommit=True) as db:
            self.assertEqual(db.execute("SELECT current_user").fetchone()[0], "lr4_runtime")
            for table, allowed, forbidden in cases:
                exists = db.execute("SELECT to_regclass(%s) IS NOT NULL", (table,)).fetchone()[0]
                if not exists:
                    self.fail(f"Таблица {table} отсутствует. Примените миграции.")
                for privilege in allowed.split(", "):
                    self.assertTrue(db.execute("SELECT has_table_privilege(%s, %s)", (table, privilege)).fetchone()[0])
                for privilege in forbidden.split(", "):
                    self.assertFalse(db.execute("SELECT has_table_privilege(%s, %s)", (table, privilege)).fetchone()[0])
            with self.assertRaises(psycopg.errors.InsufficientPrivilege):
                db.execute("DELETE FROM audit.audit_log WHERE id = 0")
            with self.assertRaises(psycopg.errors.InsufficientPrivilege):
                db.execute("UPDATE audit.audit_log SET action = 'update' WHERE id = 0")
