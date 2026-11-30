"""
Rate heads for any income (docs/rigo-parity/08-payroll-setup.md PS-21; Rigo: the Daily Rate and Hourly Rate methods, Unit
and Daily Allowance Rates, Hours Input for Hourly Income): an earning paid at a rate per unit, day or hour. The amount on
the employee's salary is the rate; a run pays rate × units, the units from a run input or, for days and hours, from
attendance (a half day counts 0.5). A run input then carries units in place of an amount.
"""
from django.db import migrations, models

FORWARD = """
ALTER TABLE public.salary_component
    ADD COLUMN rate_basis text CHECK (rate_basis IS NULL OR rate_basis IN ('unit', 'day', 'hour'));
ALTER TABLE public.payroll_input
    ADD COLUMN units numeric(10,2) CHECK (units IS NULL OR (units > 0 AND amount = 0));
"""

BACKWARD = """
ALTER TABLE public.payroll_input DROP COLUMN units;
ALTER TABLE public.salary_component DROP COLUMN rate_basis;
"""


class Migration(migrations.Migration):
    dependencies = [
        ('empora', '0105_run_name'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, BACKWARD)],
            state_operations=[
                migrations.AddField(model_name='salarycomponent', name='rate_basis',
                                    field=models.TextField(blank=True, null=True,
                                                           choices=[('unit', 'Per unit'), ('day', 'Per day'), ('hour', 'Per hour')])),
                migrations.AddField(model_name='payrollinput', name='units',
                                    field=models.DecimalField(blank=True, null=True, max_digits=10, decimal_places=2)),
            ],
        ),
    ]
