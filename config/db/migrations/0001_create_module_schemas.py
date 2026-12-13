"""Создать схемы хранения восьми модулей по ADR-002."""

from django.db import migrations


MODULE_SCHEMAS = (
    "accounts",
    "access_control",
    "classes",
    "projects",
    "moderation",
    "notifications",
    "reports",
    "audit",
)


class Migration(migrations.Migration):
    initial = True
    dependencies = []
    operations = [
        migrations.RunSQL(
            sql=[f'CREATE SCHEMA "{schema}"' for schema in MODULE_SCHEMAS],
            reverse_sql=[f'DROP SCHEMA "{schema}"' for schema in reversed(MODULE_SCHEMAS)],
        ),
    ]
