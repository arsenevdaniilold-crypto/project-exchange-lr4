from django.db import migrations


DEFAULTS = {
    "catalog_min_rating": "4.50",
    "catalog_min_grades": "2",
    "project_lock_minutes": "30",
    "email_token_hours": "24",
}


def insert_defaults(apps, schema_editor):
    settings = apps.get_model("moderation", "SystemSetting")
    for key, value in DEFAULTS.items():
        settings.objects.using(schema_editor.connection.alias).get_or_create(key=key, defaults={"value": value})


class Migration(migrations.Migration):
    dependencies = [("moderation", "0001_initial")]
    operations = [migrations.RunPython(insert_defaults, migrations.RunPython.noop)]
