"""
Add-on pay (docs/rigo-parity/07-payroll-processing.md PP-15; Rigo: Add-on Pay › New add-on pay): a run has a name that
lists and payslips show ("Dashain Bonus"), and "Show this add-on in payslip". A run whose payslips are not shown is
never published to employees, but its pay counts in their tax and their tax certificate as any locked payslip does.
"""
from django.db import migrations, models

FORWARD = """
ALTER TABLE public.payroll_run
    ADD COLUMN name text CHECK (name IS NULL OR length(name) BETWEEN 1 AND 120),
    ADD COLUMN show_on_payslip boolean NOT NULL DEFAULT true;
"""

BACKWARD = """
ALTER TABLE public.payroll_run DROP COLUMN show_on_payslip, DROP COLUMN name;
"""


class Migration(migrations.Migration):
    dependencies = [
        ('empora', '0095_festival_rule'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, BACKWARD)],
            state_operations=[
                migrations.AddField(model_name='payrollrun', name='name', field=models.TextField(blank=True, null=True)),
                migrations.AddField(model_name='payrollrun', name='show_on_payslip', field=models.BooleanField(db_default=True)),
            ],
        ),
    ]
