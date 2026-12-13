from django.db import migrations


SUBJECTS = ("Информатика", "Математика", "Физика", "История", "Иностранный язык")


def seed_subjects(apps, schema_editor):
    subjects = apps.get_model("projects", "Subject")
    for name in SUBJECTS:
        subjects.objects.using(schema_editor.connection.alias).get_or_create(name=name)


class Migration(migrations.Migration):
    dependencies = [("projects", "0001_initial")]

    operations = [
        migrations.RunPython(seed_subjects, reverse_code=migrations.RunPython.noop),
        migrations.RunSQL(
            sql="""
                CREATE FUNCTION projects.reject_project_delete() RETURNS trigger
                LANGUAGE plpgsql AS $$
                BEGIN
                    RAISE EXCEPTION 'archive the project instead of deleting it' USING ERRCODE = '42501';
                END;
                $$;
                CREATE TRIGGER project_archive_only
                    BEFORE DELETE ON projects.project FOR EACH STATEMENT
                    EXECUTE FUNCTION projects.reject_project_delete();
            """,
            reverse_sql="""
                DROP TRIGGER project_archive_only ON projects.project;
                DROP FUNCTION projects.reject_project_delete();
            """,
        ),
    ]
