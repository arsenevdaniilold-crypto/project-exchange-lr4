"""Подключить в схеме accounts ссылки на появившиеся подразделения и группы."""

from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0002_tighten_account_constraints"),
        ("access", "0002_department_hierarchy"),
    ]
    operations = [
        migrations.RunSQL(
            sql="""
                ALTER TABLE accounts.user_account
                DROP CONSTRAINT IF EXISTS account_department_fk,
                DROP CONSTRAINT IF EXISTS account_group_fk,
                ADD CONSTRAINT account_department_fk FOREIGN KEY (department_id)
                    REFERENCES access_control.department(id) ON DELETE RESTRICT,
                ADD CONSTRAINT account_group_fk FOREIGN KEY (group_id)
                    REFERENCES access_control.study_group(id) ON DELETE RESTRICT
            """,
            reverse_sql="""
                ALTER TABLE accounts.user_account
                DROP CONSTRAINT account_department_fk, DROP CONSTRAINT account_group_fk
            """,
        ),
    ]
