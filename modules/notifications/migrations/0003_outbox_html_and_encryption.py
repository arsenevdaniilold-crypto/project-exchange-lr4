from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("notifications", "0002_notification_message")]

    operations = [
        migrations.AddField(model_name="emailoutbox", name="html_body",
                            field=models.TextField(blank=True, default="")),
        migrations.AddField(model_name="emailoutbox", name="is_encrypted",
                            field=models.BooleanField(default=False)),
    ]
