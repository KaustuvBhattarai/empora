"""
Year-end leave encashment lines (docs/rigo-parity/05-leave.md LV-3), as RigoHR pays them at HKU: when HR applies the
leave year-end, the days a type pays out (after carry forward, up to its year-end cap) leave the ledger on the year's
last day and wait here, pending, until a pay run pays them under Leave Encashment (days × basic ÷ the company's
divisor). A run claims the pending lines of its people when HR includes them (pay_run_id), and its lock marks them
paid (payslip_id, paid_at). A line is never removed: HR cancels a pending one with a reason, which gives the days back.

A new, empty table: no company's settings or data change. Reversible (the table is dropped).
"""
import django.db.models.deletion
import django.db.models.functions.datetime
from django.db import migrations, models

FORWARD = """
CREATE TABLE public.leave_encashment (
    id uuid DEFAULT uuidv7() NOT NULL PRIMARY KEY,
    company_id uuid NOT NULL REFERENCES public.company(id),
    employee_id uuid NOT NULL REFERENCES public.employee(id),
    leave_type_id uuid NOT NULL REFERENCES public.leave_type(id),
    year_end date NOT NULL,
    kind text DEFAULT 'year_end' NOT NULL,
    balance numeric(9,3) NOT NULL,
    days numeric(9,3) NOT NULL,
    status text DEFAULT 'pending' NOT NULL,
    ledger_id uuid REFERENCES public.leave_ledger(id),
    pay_run_id uuid REFERENCES public.payroll_run(id),
    payslip_id uuid REFERENCES public.payslip(id) ON DELETE SET NULL,
    paid_at timestamp with time zone,
    created_by uuid REFERENCES public.app_user(id),
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    cancelled_by uuid REFERENCES public.app_user(id),
    cancelled_at timestamp with time zone,
    cancel_reason text,
    CONSTRAINT leave_encashment_days_check CHECK ((days > (0)::numeric)),
    CONSTRAINT leave_encashment_kind_check CHECK ((kind = ANY (ARRAY['year_end'::text]))),
    CONSTRAINT leave_encashment_status_check CHECK ((status = ANY (ARRAY['pending'::text, 'paid'::text, 'cancelled'::text]))),
    CONSTRAINT leave_encashment_once UNIQUE (employee_id, leave_type_id, year_end, kind)
);
CREATE INDEX leave_encashment_company_status_idx ON public.leave_encashment USING btree (company_id, status, employee_id);
CREATE INDEX leave_encashment_run_idx ON public.leave_encashment USING btree (pay_run_id) WHERE pay_run_id IS NOT NULL;
"""

REVERSE = """
DROP TABLE public.leave_encashment;
"""


def _fk(to, **kw):
    return models.ForeignKey(on_delete=django.db.models.deletion.DO_NOTHING, related_name='+', to=to, **kw)


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0200_leave_sandwich_exception'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.CreateModel(
                    name='LeaveEncashment',
                    fields=[
                        ('id', models.UUIDField(db_default=models.Func(function='uuidv7', output_field=models.UUIDField()), primary_key=True,
                                                serialize=False)),
                        ('year_end', models.DateField()),
                        ('kind', models.TextField(choices=[('year_end', 'Year end')], db_default='year_end')),
                        ('balance', models.DecimalField(decimal_places=3, max_digits=9)),
                        ('days', models.DecimalField(decimal_places=3, max_digits=9)),
                        ('status', models.TextField(choices=[('pending', 'Pending'), ('paid', 'Paid'), ('cancelled', 'Cancelled')],
                                                    db_default='pending')),
                        ('paid_at', models.DateTimeField(blank=True, null=True)),
                        ('created_at', models.DateTimeField(db_default=django.db.models.functions.datetime.Now())),
                        ('cancelled_at', models.DateTimeField(blank=True, null=True)),
                        ('cancel_reason', models.TextField(blank=True, null=True)),
                        ('company', _fk('empora.company')),
                        ('employee', _fk('empora.employee')),
                        ('leave_type', _fk('empora.leavetype')),
                        ('ledger', _fk('empora.leaveledger', blank=True, null=True)),
                        ('pay_run', _fk('empora.payrollrun', blank=True, null=True)),
                        ('payslip', _fk('empora.payslip', blank=True, null=True)),
                        ('created_by', _fk('empora.appuser', blank=True, null=True, db_column='created_by')),
                        ('cancelled_by', _fk('empora.appuser', blank=True, null=True, db_column='cancelled_by')),
                    ],
                    options={'db_table': 'leave_encashment'},
                ),
            ],
        ),
    ]
