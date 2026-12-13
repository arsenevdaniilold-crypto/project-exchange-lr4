import django.db.models.deletion
import django.utils.timezone
from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True
    dependencies = [
        ("accounts", "0003_link_directory"),
        ("db", "0001_create_module_schemas"),
    ]

    operations = [
        migrations.CreateModel(
            name="AuditLog",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("action", models.CharField(max_length=32)),
                ("entity_type", models.CharField(max_length=32)),
                ("entity_id", models.PositiveBigIntegerField()),
                ("old_value", models.JSONField(null=True)),
                ("new_value", models.JSONField(null=True)),
                ("reason", models.TextField(blank=True, default="")),
                ("created_at", models.DateTimeField(default=django.utils.timezone.now)),
                ("user", models.ForeignKey(null=True, on_delete=django.db.models.deletion.PROTECT, to="accounts.useraccount")),
            ],
            options={
                "db_table": 'audit"."audit_log',
                "indexes": [models.Index(fields=["entity_type", "entity_id", "-created_at"], name="audit_entity_history_idx")],
            },
        ),
    ]
