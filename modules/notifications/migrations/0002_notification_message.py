from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("notifications", "0001_initial")]

    operations = [
        migrations.AddField(
            model_name="notification", name="message",
            field=models.CharField(max_length=1000, blank=True, default=""),
        ),
    ]
