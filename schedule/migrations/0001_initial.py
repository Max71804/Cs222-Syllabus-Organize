from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    initial = True

    dependencies = []

    operations = [
        migrations.CreateModel(
            name="Course",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("code", models.CharField(max_length=30, unique=True)),
                ("name", models.CharField(max_length=150)),
            ],
            options={"ordering": ["code"]},
        ),
        migrations.CreateModel(
            name="ScheduleItem",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("title", models.CharField(max_length=200)),
                ("date", models.DateField()),
                ("type", models.CharField(choices=[("assignment", "Assignment"), ("exam", "Exam"), ("quiz", "Quiz"), ("class", "Class meeting"), ("other", "Other")], default="assignment", max_length=20)),
                ("completed", models.BooleanField(default=False)),
                ("course", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="schedule_items", to="schedule.course")),
            ],
            options={"ordering": ["date", "id"]},
        ),
    ]
