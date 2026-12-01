from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("main_app", "0012_coursetimetableentry"),
    ]

    operations = [
        migrations.AlterField(
            model_name="coursetimetableentry",
            name="period_index",
            field=models.PositiveSmallIntegerField(
                choices=[
                    (0, "9:00 AM - 11:00 AM"),
                    (1, "11:00 AM - 1:00 PM"),
                    (3, "2:00 PM - 3:00 PM"),
                    (4, "3:00 PM - 5:00 PM"),
                ]
            ),
        ),
    ]
