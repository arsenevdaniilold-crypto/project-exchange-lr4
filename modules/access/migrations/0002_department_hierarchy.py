"""Иерархия подразделений и связи учётных записей."""

from django.db import migrations


CREATE_HIERARCHY = """
CREATE FUNCTION access_control.check_department_parent() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE parent_level varchar;
BEGIN
    IF TG_OP = 'UPDATE' AND NEW.level IS DISTINCT FROM OLD.level THEN
        RAISE EXCEPTION 'Уровень существующего подразделения менять нельзя' USING ERRCODE = '23514';
    END IF;
    IF NEW.level = 'university' THEN
        RETURN NEW;
    END IF;
    SELECT level INTO parent_level FROM access_control.department WHERE id = NEW.parent_id FOR SHARE;
    IF (NEW.level = 'faculty' AND parent_level IS DISTINCT FROM 'university')
        OR (NEW.level = 'chair' AND parent_level IS DISTINCT FROM 'faculty') THEN
        RAISE EXCEPTION 'Недопустимый уровень вышестоящего подразделения' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER department_parent_level
BEFORE INSERT OR UPDATE OF level, parent_id ON access_control.department
FOR EACH ROW EXECUTE FUNCTION access_control.check_department_parent();
ALTER TABLE accounts.user_account
ADD CONSTRAINT account_department_fk FOREIGN KEY (department_id)
REFERENCES access_control.department(id) ON DELETE RESTRICT,
ADD CONSTRAINT account_group_fk FOREIGN KEY (group_id)
REFERENCES access_control.study_group(id) ON DELETE RESTRICT;
"""

DROP_HIERARCHY = """
ALTER TABLE accounts.user_account DROP CONSTRAINT account_department_fk, DROP CONSTRAINT account_group_fk;
DROP TRIGGER department_parent_level ON access_control.department;
DROP FUNCTION access_control.check_department_parent();
"""


def create_university(apps, schema_editor):
    department = apps.get_model("access", "Department")
    department.objects.using(schema_editor.connection.alias).get_or_create(
        level="university", defaults={"name": "Югорский государственный университет"},
    )


class Migration(migrations.Migration):
    dependencies = [
        ("access", "0001_initial"),
        ("accounts", "0002_tighten_account_constraints"),
    ]
    operations = [
        migrations.RunSQL(CREATE_HIERARCHY, reverse_sql=DROP_HIERARCHY),
        migrations.RunPython(create_university, reverse_code=migrations.RunPython.noop),
    ]
