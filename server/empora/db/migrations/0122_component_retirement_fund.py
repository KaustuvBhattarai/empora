"""
Custom retirement funds (docs/rigo-parity/09-payroll-reports.md PR-22; the flag is PS-17's, docs/rigo-parity/
08-payroll-setup.md): salary_component.retirement_fund marks a pay head as a retirement fund other than SSF, PF and
CIT. The Custom Retirement Fund report and the Other Fund sheet of Retirement Fund Deposit read those heads' payslip
lines. Off for every existing head, so nothing changes until HR turns it on.

The payroll-tax work's 0096_retirement_options adds the same column and the model field, so this migration runs after
it, adds the column only if it is missing and changes no model state; going back leaves it in place for 0096.
"""
from django.db import migrations

FORWARD = r"""
ALTER TABLE public.salary_component ADD COLUMN IF NOT EXISTS retirement_fund boolean NOT NULL DEFAULT false;
"""

# Kept on the way back: the column may belong to the payroll-tax work's 0096.
REVERSE = migrations.RunSQL.noop


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0121_etds_codes_rule_proposed'),
        ('empora', '0096_retirement_options'),
    ]

    operations = [
        migrations.RunSQL(FORWARD, REVERSE),
    ]
