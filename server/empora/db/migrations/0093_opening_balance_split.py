"""
Opening incomes and taxes paid in Rigo's shape (PS-5): the retirement deductions by fund (SSF, PF, CIT, other), the
remote area deduction, the SST paid apart from the TDS, and whether the gross already includes the employer's
contributions (Rigo's "Include all incomes including SSF, PF or other RF in Gross income"). Existing rows keep their
meaning: no split, the gross without the employer's contributions.
"""
from django.db import migrations, models

FORWARD = r"""
ALTER TABLE public.payroll_opening_balance
    ADD COLUMN ssf_deduction numeric(14,2) NOT NULL DEFAULT 0,
    ADD COLUMN pf_deduction numeric(14,2) NOT NULL DEFAULT 0,
    ADD COLUMN cit_deduction numeric(14,2) NOT NULL DEFAULT 0,
    ADD COLUMN other_rf_deduction numeric(14,2) NOT NULL DEFAULT 0,
    ADD COLUMN remote_area_deduction numeric(14,2) NOT NULL DEFAULT 0,
    ADD COLUMN sst_paid numeric(14,2) NOT NULL DEFAULT 0,
    ADD COLUMN gross_includes_employer boolean NOT NULL DEFAULT false;
"""

REVERSE = r"""
ALTER TABLE public.payroll_opening_balance
    DROP COLUMN gross_includes_employer, DROP COLUMN sst_paid, DROP COLUMN remote_area_deduction,
    DROP COLUMN other_rf_deduction, DROP COLUMN cit_deduction, DROP COLUMN pf_deduction, DROP COLUMN ssf_deduction;
"""


def _money(name):
    return migrations.AddField(model_name='payrollopeningbalance', name=name,
                               field=models.DecimalField(max_digits=14, decimal_places=2, db_default=0))


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0092_component_service_proration'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                _money('ssf_deduction'), _money('pf_deduction'), _money('cit_deduction'), _money('other_rf_deduction'),
                _money('remote_area_deduction'), _money('sst_paid'),
                migrations.AddField(model_name='payrollopeningbalance', name='gross_includes_employer',
                                    field=models.BooleanField(db_default=False)),
            ],
        ),
    ]
