from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("projects", "0003_allow_owner_maintenance")]

    operations = [
        migrations.AddField(
            model_name="comment", name="is_grade_feedback", field=models.BooleanField(default=False),
        ),
    ]
