from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [("audit", "0002_protect_audit_log")]

    operations = [
        migrations.RunSQL(
            sql="DROP TRIGGER audit_log_insert_only ON audit.audit_log;",
            reverse_sql="""
                CREATE TRIGGER audit_log_insert_only
                    BEFORE UPDATE OR DELETE ON audit.audit_log
                    FOR EACH STATEMENT EXECUTE FUNCTION audit.reject_audit_log_change();
            """,
        ),
    ]
