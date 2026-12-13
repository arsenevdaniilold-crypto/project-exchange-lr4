"""Сохранить единственный университетский scope и строгие ссылки на аккаунт."""

from django.db import migrations


def replace_foreign_keys(on_delete):
    return f"""
    DO $$
    DECLARE
        fk record;
    BEGIN
        FOR fk IN
            SELECT c.conname, a.attname
            FROM pg_constraint c
            JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = c.conkey[1]
            WHERE c.contype = 'f'
              AND c.conrelid = 'access_control.user_role'::regclass
              AND c.confrelid = 'accounts.user_account'::regclass
        LOOP
            EXECUTE format(
                'ALTER TABLE access_control.user_role DROP CONSTRAINT %I, '
                'ADD CONSTRAINT %I FOREIGN KEY (%I) REFERENCES accounts.user_account(id) {on_delete}',
                fk.conname, fk.conname, fk.attname
            );
        END LOOP;
    END;
    $$;
    """


CANONICAL_SCOPE = """
CREATE FUNCTION access_control.check_user_role_scope() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF EXISTS (
        SELECT FROM access_control.department WHERE id = NEW.department_id AND level = 'university'
    ) THEN
        RAISE EXCEPTION 'Область всего университета записывается как NULL' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER user_role_canonical_scope
BEFORE INSERT OR UPDATE OF department_id ON access_control.user_role
FOR EACH ROW EXECUTE FUNCTION access_control.check_user_role_scope();
"""

DROP_CANONICAL_SCOPE = """
DROP TRIGGER user_role_canonical_scope ON access_control.user_role;
DROP FUNCTION access_control.check_user_role_scope();
"""


class Migration(migrations.Migration):
    dependencies = [("access", "0002_department_hierarchy")]
    operations = [
        migrations.RunSQL(
            sql=replace_foreign_keys("ON DELETE RESTRICT"),
            reverse_sql=replace_foreign_keys("DEFERRABLE INITIALLY DEFERRED"),
        ),
        migrations.RunSQL(CANONICAL_SCOPE, reverse_sql=DROP_CANONICAL_SCOPE),
    ]
