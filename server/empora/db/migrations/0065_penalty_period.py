"""
The late penalty calculation's period (AT-18): late_penalty_run.period_from and period_to, the days counted for the
payroll month (its BS month, or a custom date range HR chose). Null on runs made before: their BS month.

Add-only and reversible.
"""
from django.db import migrations, models

FORWARD = r"""
ALTER TABLE public.late_penalty_run ADD COLUMN period_from date, ADD COLUMN period_to date;
ALTER TABLE public.late_penalty_run ADD CONSTRAINT late_penalty_run_period_check
    CHECK (((period_from IS NULL) = (period_to IS NULL)) AND (period_from IS NULL OR period_from <= period_to));
"""

REVERSE = r"""
ALTER TABLE public.late_penalty_run DROP COLUMN period_to, DROP COLUMN period_from;
"""


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0064_employee_ot_rule'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.AddField(model_name='latepenaltyrun', name='period_from', field=models.DateField(blank=True, null=True)),
                migrations.AddField(model_name='latepenaltyrun', name='period_to', field=models.DateField(blank=True, null=True)),
            ],
        ),
    ]
