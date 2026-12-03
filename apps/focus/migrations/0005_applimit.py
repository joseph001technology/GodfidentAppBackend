import django.db.models.deletion
import django.utils.timezone
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("focus", "0004_focussession_purpose"),
    ]

    operations = [
        migrations.CreateModel(
            name="AppLimit",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("package_name", models.CharField(max_length=300)),
                ("app_name", models.CharField(blank=True, max_length=200)),
                ("daily_limit_minutes", models.PositiveIntegerField()),
                ("set_at", models.DateTimeField(default=django.utils.timezone.now)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "user",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="app_limits",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                "db_table": "app_limits",
                "ordering": ["app_name", "id"],
                "unique_together": {("user", "package_name")},
            },
        ),
    ]
