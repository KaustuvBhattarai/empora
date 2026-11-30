"""
Stopped pay paid back on resume (docs/rigo-parity/07-payroll-processing.md PP-5). Whether the months a stop held back
are paid when pay resumes is the company's choice (payroll policy 'stoppedPay'; the default is not paid back, as Rigo's
Stop Payment). When they are, the regular run that pays them is recorded on the stop, so they are paid once.

Add-only and reversible.
"""
import django.db.models.deletion
from django.db import migrations, models

FORWARD = """
ALTER TABLE public.pay_stop ADD COLUMN paid_back_run_id uuid REFERENCES public.payroll_run(id);
"""

REVERSE = """
ALTER TABLE public.pay_stop DROP COLUMN paid_back_run_id;
"""


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0113_pay_stop'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.AddField(
                    model_name='paystop',
                    name='paid_back_run',
                    field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.DO_NOTHING, related_name='+',
                                            to='empora.payrollrun'),
                ),
            ],
        ),
    ]
