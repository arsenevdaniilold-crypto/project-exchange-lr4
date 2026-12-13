from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [("projects", "0002_subjects_and_project_protection")]

    operations = [
        migrations.RunSQL(
            sql="DROP TRIGGER project_archive_only ON projects.project;",
            reverse_sql="""
                CREATE TRIGGER project_archive_only
                    BEFORE DELETE ON projects.project FOR EACH STATEMENT
                    EXECUTE FUNCTION projects.reject_project_delete();
            """,
        ),
    ]
