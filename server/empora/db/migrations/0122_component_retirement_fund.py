"""
Custom retirement funds (docs/rigo-parity/09-payroll-reports.md PR-22; the flag is PS-17's, docs/rigo-parity/
08-payroll-setup.md): salary_component.retirement_fund marks a pay head as a retirement fund other than SSF, PF and
CIT. The Custom Retirement Fund report and the Other Fund sheet of Retirement Fund Deposit read those heads' payslip
lines. Off for every existing head, so nothing changes until HR turns it on.

Reversible: going back drops the column.
"""
from django.db import migrations, models

FORWARD = r"""
ALTER TABLE public.salary_component ADD COLUMN retirement_fund boolean NOT NULL DEFAULT false;
"""

REVERSE = r"""
ALTER TABLE public.salary_component DROP COLUMN retirement_fund;
"""


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0121_etds_codes_rule_proposed'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.AddField(model_name='salarycomponent', name='retirement_fund', field=models.BooleanField(db_default=False)),
            ],
        ),
    ]
