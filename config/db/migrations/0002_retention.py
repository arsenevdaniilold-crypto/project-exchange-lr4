"""Ограниченные операции обслуживания для роли без права DELETE на журналы и проекты."""

from django.db import migrations


PURGE = """
CREATE FUNCTION projects.expire_project(target bigint) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    PERFORM id FROM projects.project
        WHERE id = target AND archived_at < CURRENT_TIMESTAMP - interval '3 years' FOR UPDATE;
    IF NOT FOUND THEN RETURN false; END IF;
    DELETE FROM projects.project_revision WHERE project_id = target;
    DELETE FROM projects.project_like WHERE project_id = target;
    DELETE FROM projects.comment WHERE project_id = target;
    DELETE FROM projects.project WHERE id = target;
    RETURN true;
END;
$$;

CREATE FUNCTION audit.expire_logs() RETURNS bigint
LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
    WITH expired AS (
        DELETE FROM audit.audit_log WHERE created_at < CURRENT_TIMESTAMP - interval '3 years' RETURNING id
    ) SELECT count(*) FROM expired;
$$;

CREATE FUNCTION accounts.expire_logins() RETURNS bigint
LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
    WITH expired AS (
        DELETE FROM accounts.login_log WHERE attempted_at < CURRENT_TIMESTAMP - interval '3 years' RETURNING id
    ) SELECT count(*) FROM expired;
$$;

REVOKE ALL ON FUNCTION projects.expire_project(bigint), audit.expire_logs(), accounts.expire_logins() FROM PUBLIC;
"""


class Migration(migrations.Migration):
    dependencies = [
        ("db", "0001_create_module_schemas"),
        ("projects", "0006_project_revision"),
        ("audit", "0005_scheduled_run"),
        ("accounts", "0005_profile_name_revision"),
    ]
    operations = [
        migrations.RunSQL(PURGE, reverse_sql="""
            DROP FUNCTION projects.expire_project(bigint);
            DROP FUNCTION audit.expire_logs();
            DROP FUNCTION accounts.expire_logins();
        """),
    ]
