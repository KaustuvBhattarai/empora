"""
Check-in channels per branch (AD-6; Rigo's Add Branch > Mobile and Web Attendance): branch.web_clock_in and
branch.mobile_clock_in. NULL (the default) follows the company's attendance policy, so no existing branch changes.

Add-only and reversible.
"""
from django.db import migrations, models

FORWARD = """
ALTER TABLE public.branch ADD COLUMN web_clock_in boolean, ADD COLUMN mobile_clock_in boolean;
"""

REVERSE = """
ALTER TABLE public.branch DROP COLUMN web_clock_in, DROP COLUMN mobile_clock_in;
"""


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0199_merge_2100'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.AddField(model_name='branch', name='web_clock_in', field=models.BooleanField(blank=True, null=True)),
                migrations.AddField(model_name='branch', name='mobile_clock_in', field=models.BooleanField(blank=True, null=True)),
            ],
        ),
    ]
