from django.db import migrations


def mark_teacher_feedback(apps, schema_editor):
    database = schema_editor.connection.alias
    comments = apps.get_model("projects", "Comment").objects.using(database)
    grades = apps.get_model("moderation", "Grade").objects.using(database)
    related = grades.filter(kind="teacher", comment_id__isnull=False).values_list("comment_id", flat=True)
    comments.filter(pk__in=related).update(is_grade_feedback=True)


class Migration(migrations.Migration):
    dependencies = [
        ("projects", "0004_private_grade_feedback"),
        ("moderation", "0002_default_settings"),
    ]

    operations = [migrations.RunPython(mark_teacher_feedback, migrations.RunPython.noop)]
