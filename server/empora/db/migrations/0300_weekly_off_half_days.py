"""
Half-day weekly off (LV-15): a weekday HR marks as a half day off, the first or the second half of the day, as Rigo's
Weekly Off Days allows. Stored beside the full-day weekdays as a map {weekday: 'first' | 'second'}; a weekday is never in
both. New column with an empty default: no company's weekly off changes.
Reversible (the columns are dropped).
"""
from django.db import migrations, models

FORWARD = """
ALTER TABLE public.company_weekly_off ADD COLUMN half_days jsonb NOT NULL DEFAULT '{}'::jsonb;
ALTER TABLE public.employee_weekly_off ADD COLUMN half_days jsonb NOT NULL DEFAULT '{}'::jsonb;
"""

REVERSE = """
ALTER TABLE public.employee_weekly_off DROP COLUMN half_days;
ALTER TABLE public.company_weekly_off DROP COLUMN half_days;
"""


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0299_merge_0101'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.AddField(model_name='companyweeklyoff', name='half_days',
                                    field=models.JSONField(db_default={}, default=dict)),
                migrations.AddField(model_name='employeeweeklyoff', name='half_days',
                                    field=models.JSONField(db_default={}, default=dict)),
            ],
        ),
    ]
