import os

from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from django.views.decorators.debug import sensitive_variables
from psycopg import sql


RUNTIME_ROLE = "lr4_runtime"
SCHEMAS = ("accounts", "access_control", "classes", "projects", "moderation", "notifications", "reports", "audit")
READ_WRITE_TABLES = {
    ("accounts", "login_log"): "SELECT, INSERT",
    ("accounts", "profile_name_revision"): "SELECT, INSERT, DELETE",
    ("audit", "audit_log"): "SELECT, INSERT",
    ("projects", "project"): "SELECT, INSERT, UPDATE",
    ("projects", "project_revision"): "SELECT, INSERT",
}


class Command(BaseCommand):
    help = "Создать отдельную роль PostgreSQL для запуска приложения после миграций."

    @sensitive_variables()
    @transaction.atomic
    def handle(self, *args, **options):
        password = os.environ.get("LR4_RUNTIME_DB_PASSWORD", "")
        if len(password) < 24:
            raise CommandError("Задайте LR4_RUNTIME_DB_PASSWORD длиной от 24 символов.")
        name = sql.Identifier(RUNTIME_ROLE)
        with connection.cursor() as cursor:
            cursor.execute("SELECT current_user, current_database()")
            current_user, database = cursor.fetchone()
            if current_user == RUNTIME_ROLE:
                raise CommandError("Запустите команду с учётной записью для миграций.")
            cursor.execute("SELECT oid FROM pg_roles WHERE rolname = %s", (RUNTIME_ROLE,))
            existing = cursor.fetchone()
            if existing is not None:
                cursor.execute("SELECT EXISTS(SELECT FROM pg_auth_members WHERE member = %s)", (existing[0],))
                if cursor.fetchone()[0]:
                    raise CommandError("У существующей роли приложения есть назначения других ролей.")
            operation = sql.SQL("CREATE ROLE" if existing is None else "ALTER ROLE")
            cursor.execute(
                sql.SQL("{} {} LOGIN PASSWORD {} NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS").format(
                    operation, name, sql.Literal(password),
                ),
            )
            cursor.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(sql.Identifier(database), name))
            cursor.execute(sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(name))
            cursor.execute(sql.SQL("GRANT SELECT ON TABLE public.django_migrations TO {}").format(name))
            for schema_name in SCHEMAS:
                schema = sql.Identifier(schema_name)
                cursor.execute(sql.SQL("GRANT USAGE ON SCHEMA {} TO {}").format(schema, name))
                cursor.execute(sql.SQL("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA {} TO {}").format(schema, name))
                cursor.execute(sql.SQL("REVOKE ALL ON ALL TABLES IN SCHEMA {} FROM {}").format(schema, name))
                cursor.execute("SELECT tablename FROM pg_tables WHERE schemaname = %s", (schema_name,))
                tables = [row[0] for row in cursor.fetchall()]
                for table in tables:
                    privileges = READ_WRITE_TABLES.get((schema_name, table), "SELECT, INSERT, UPDATE, DELETE")
                    relation = sql.Identifier(schema_name, table)
                    cursor.execute(sql.SQL("GRANT {} ON TABLE {} TO {}").format(sql.SQL(privileges), relation, name))
            cursor.execute(sql.SQL(
                "GRANT EXECUTE ON FUNCTION projects.expire_project(bigint), audit.expire_logs(), "
                "accounts.expire_logins() TO {}"
            ).format(name))
        self.stdout.write(self.style.SUCCESS("Роль lr4_runtime и права приложения настроены."))
