"""
Defer pay (docs/rigo-parity/07-payroll-processing.md PP-23), as Rigo's Defer Payment: pay held for a BS month before
its run exists. payroll_hold.run_id becomes optional, with the month (defer_bs_year, defer_bs_month) of a deferral; calculating
that month's regular run turns the deferral into a normal hold of the run. A row has a run or a month (or both, once
the deferral is in a run). One open deferral per employee and month.

Reversible while no deferral is waiting without a run.
"""
from django.db import migrations, models

FORWARD = """
ALTER TABLE public.payroll_hold ALTER COLUMN run_id DROP NOT NULL;
ALTER TABLE public.payroll_hold ADD COLUMN defer_bs_year smallint;
ALTER TABLE public.payroll_hold ADD COLUMN defer_bs_month smallint;
ALTER TABLE public.payroll_hold ADD CONSTRAINT payroll_hold_run_or_month_check
    CHECK (((run_id IS NOT NULL) OR ((defer_bs_year IS NOT NULL) AND (defer_bs_month IS NOT NULL))));
ALTER TABLE public.payroll_hold ADD CONSTRAINT payroll_hold_month_check
    CHECK (((defer_bs_month IS NULL) OR ((defer_bs_month >= 1) AND (defer_bs_month <= 12))));
CREATE UNIQUE INDEX payroll_hold_one_deferral ON public.payroll_hold USING btree (employee_id, defer_bs_year, defer_bs_month)
    WHERE ((defer_bs_year IS NOT NULL) AND (status = ANY (ARRAY['held'::text, 'releasing'::text])));
"""

REVERSE = """
DROP INDEX public.payroll_hold_one_deferral;
ALTER TABLE public.payroll_hold DROP CONSTRAINT payroll_hold_month_check;
ALTER TABLE public.payroll_hold DROP CONSTRAINT payroll_hold_run_or_month_check;
ALTER TABLE public.payroll_hold DROP COLUMN defer_bs_month;
ALTER TABLE public.payroll_hold DROP COLUMN defer_bs_year;
ALTER TABLE public.payroll_hold ALTER COLUMN run_id SET NOT NULL;
"""


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0116_arrears_paid'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.AlterField(
                    model_name='payrollhold',
                    name='run',
                    field=models.ForeignKey(blank=True, null=True, on_delete=models.deletion.DO_NOTHING,
                                            related_name='payroll_holds_as_run', to='empora.payrollrun'),
                ),
                migrations.AddField(model_name='payrollhold', name='defer_bs_year', field=models.SmallIntegerField(blank=True, null=True)),
                migrations.AddField(model_name='payrollhold', name='defer_bs_month', field=models.SmallIntegerField(blank=True, null=True)),
            ],
        ),
    ]
