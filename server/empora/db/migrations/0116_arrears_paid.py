"""
Arrears paid inside the regular run (docs/rigo-parity/07-payroll-processing.md PP-21), as Rigo's Arrear Review.

arrears_paid: for one employee and one locked month (the source run that paid it), the arrears a later run paid for
it: the difference worked out (amount, with its basic-pay part) and what was paid (paid_amount: the same, or HR's
override in the Arrear Review). A month's arrears are paid once: later runs pay only the difference not yet paid, and a
separate arrears run refuses months a regular run already paid. Rows of a run are written again each time it is
calculated; those of a cancelled run do not count.

Add-only and reversible.
"""
import django.db.models.deletion
import django.db.models.functions.datetime
from django.db import migrations, models

FORWARD = """
CREATE TABLE public.arrears_paid (
    id uuid DEFAULT uuidv7() NOT NULL,
    company_id uuid NOT NULL,
    employee_id uuid NOT NULL,
    source_run_id uuid NOT NULL,
    bs_year smallint NOT NULL,
    bs_month smallint NOT NULL,
    paid_run_id uuid NOT NULL,
    amount numeric(14,2) NOT NULL,
    basic_amount numeric(14,2) DEFAULT 0 NOT NULL,
    paid_amount numeric(14,2) NOT NULL,
    overridden boolean DEFAULT false NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT arrears_paid_pkey PRIMARY KEY (id),
    CONSTRAINT arrears_paid_month_check CHECK (((bs_month >= 1) AND (bs_month <= 12))),
    CONSTRAINT arrears_paid_company_id_fkey FOREIGN KEY (company_id) REFERENCES public.company(id),
    CONSTRAINT arrears_paid_employee_id_fkey FOREIGN KEY (employee_id) REFERENCES public.employee(id),
    CONSTRAINT arrears_paid_source_run_id_fkey FOREIGN KEY (source_run_id) REFERENCES public.payroll_run(id),
    CONSTRAINT arrears_paid_paid_run_id_fkey FOREIGN KEY (paid_run_id) REFERENCES public.payroll_run(id),
    CONSTRAINT arrears_paid_one UNIQUE (paid_run_id, employee_id, source_run_id)
);
CREATE INDEX arrears_paid_employee_idx ON public.arrears_paid USING btree (employee_id, source_run_id);
"""

REVERSE = """
DROP TABLE public.arrears_paid;
"""


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0115_pay_change_batch'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.CreateModel(
                    name='ArrearsPaid',
                    fields=[
                        ('id', models.UUIDField(db_default=models.Func(function='uuidv7', output_field=models.UUIDField()), primary_key=True,
                                                serialize=False)),
                        ('bs_year', models.SmallIntegerField()),
                        ('bs_month', models.SmallIntegerField()),
                        ('amount', models.DecimalField(decimal_places=2, max_digits=14)),
                        ('basic_amount', models.DecimalField(db_default=0, decimal_places=2, max_digits=14)),
                        ('paid_amount', models.DecimalField(decimal_places=2, max_digits=14)),
                        ('overridden', models.BooleanField(db_default=False)),
                        ('created_at', models.DateTimeField(db_default=django.db.models.functions.datetime.Now())),
                        ('company', models.ForeignKey(on_delete=django.db.models.deletion.DO_NOTHING, related_name='+', to='empora.company')),
                        ('employee', models.ForeignKey(on_delete=django.db.models.deletion.DO_NOTHING, related_name='+', to='empora.employee')),
                        ('source_run', models.ForeignKey(on_delete=django.db.models.deletion.DO_NOTHING, related_name='+',
                                                         to='empora.payrollrun')),
                        ('paid_run', models.ForeignKey(on_delete=django.db.models.deletion.DO_NOTHING, related_name='+',
                                                       to='empora.payrollrun')),
                    ],
                    options={'db_table': 'arrears_paid', 'unique_together': {('paid_run', 'employee', 'source_run')}},
                ),
            ],
        ),
    ]
