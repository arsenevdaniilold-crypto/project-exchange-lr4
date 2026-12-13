from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [("audit", "0001_initial")]

    operations = [
        migrations.RunSQL(
            sql="""
                CREATE FUNCTION audit.reject_audit_log_change() RETURNS trigger
                LANGUAGE plpgsql AS $$
                BEGIN
                    RAISE EXCEPTION 'audit_log accepts inserts only' USING ERRCODE = '42501';
                END;
                $$;
                CREATE TRIGGER audit_log_insert_only
                    BEFORE UPDATE OR DELETE ON audit.audit_log
                    FOR EACH STATEMENT EXECUTE FUNCTION audit.reject_audit_log_change();
            """,
            reverse_sql="""
                DROP TRIGGER audit_log_insert_only ON audit.audit_log;
                DROP FUNCTION audit.reject_audit_log_change();
            """,
        ),
    ]
