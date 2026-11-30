"""
Salary attendance (AT-4), as RigoHR's Salary Attendance has it:

* payroll_period.attendance_cutoff: RigoHR's "Check for ABS / UPL till". Locking attendance locks the days up to it; the
  days after it are paid as worked and carried to the next period. None means the period's last day.
* attendance_carry: a day after the cut-off (employee, date, the period it was carried from). The next regular run
  counts its loss of pay as the previous period's and settles it (settled_run_id), and its lock locks the day.
* attendance_reopen: one employee's attendance re-opened in a run that is not locked, with the reason; relocked_at is
  set when attendance is locked again. While it is open the employee's days of that period can change.

Add-only. Reversible: going back drops the tables and the column.
"""
import django.db.models.deletion
import django.db.models.functions.datetime
from django.db import migrations, models

FORWARD = r"""
ALTER TABLE public.payroll_period ADD COLUMN attendance_cutoff date;
ALTER TABLE public.payroll_period ADD CONSTRAINT payroll_period_cutoff_in_period
    CHECK (attendance_cutoff IS NULL OR (attendance_cutoff >= start_ad AND attendance_cutoff <= end_ad));

CREATE TABLE public.attendance_carry (
    id uuid DEFAULT uuidv7() NOT NULL,
    company_id uuid NOT NULL,
    employee_id uuid NOT NULL,
    local_date date NOT NULL,
    from_period_id uuid NOT NULL,
    settled_run_id uuid,
    settled_at timestamp with time zone,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT attendance_carry_pkey PRIMARY KEY (id),
    CONSTRAINT attendance_carry_one_per_day UNIQUE (employee_id, local_date),
    CONSTRAINT attendance_carry_company_id_fkey FOREIGN KEY (company_id) REFERENCES public.company(id),
    CONSTRAINT attendance_carry_employee_id_fkey FOREIGN KEY (employee_id) REFERENCES public.employee(id),
    CONSTRAINT attendance_carry_from_period_id_fkey FOREIGN KEY (from_period_id) REFERENCES public.payroll_period(id),
    CONSTRAINT attendance_carry_settled_run_id_fkey FOREIGN KEY (settled_run_id) REFERENCES public.payroll_run(id)
);
CREATE INDEX attendance_carry_open_idx ON public.attendance_carry USING btree (company_id, from_period_id)
    WHERE settled_at IS NULL;

CREATE TABLE public.attendance_reopen (
    id uuid DEFAULT uuidv7() NOT NULL,
    company_id uuid NOT NULL,
    run_id uuid NOT NULL,
    employee_id uuid NOT NULL,
    reason text NOT NULL,
    reopened_by uuid,
    reopened_at timestamp with time zone DEFAULT now() NOT NULL,
    relocked_at timestamp with time zone,
    CONSTRAINT attendance_reopen_pkey PRIMARY KEY (id),
    CONSTRAINT attendance_reopen_reason_check CHECK (length(btrim(reason)) >= 3),
    CONSTRAINT attendance_reopen_company_id_fkey FOREIGN KEY (company_id) REFERENCES public.company(id),
    CONSTRAINT attendance_reopen_run_id_fkey FOREIGN KEY (run_id) REFERENCES public.payroll_run(id),
    CONSTRAINT attendance_reopen_employee_id_fkey FOREIGN KEY (employee_id) REFERENCES public.employee(id),
    CONSTRAINT attendance_reopen_reopened_by_fkey FOREIGN KEY (reopened_by) REFERENCES public.app_user(id)
);
CREATE UNIQUE INDEX attendance_reopen_open_idx ON public.attendance_reopen USING btree (run_id, employee_id)
    WHERE relocked_at IS NULL;
"""

REVERSE = r"""
DROP TABLE public.attendance_reopen;
DROP TABLE public.attendance_carry;
ALTER TABLE public.payroll_period DROP CONSTRAINT payroll_period_cutoff_in_period;
ALTER TABLE public.payroll_period DROP COLUMN attendance_cutoff;
"""

_ID = ('id', models.UUIDField(db_default=models.Func(function='uuidv7', output_field=models.UUIDField()), primary_key=True,
                              serialize=False))


def _fk(to, related_name, **kw):
    return models.ForeignKey(on_delete=django.db.models.deletion.DO_NOTHING, related_name=related_name, to=to, **kw)


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0052_attendance_travel_status'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.AddField(model_name='payrollperiod', name='attendance_cutoff',
                                    field=models.DateField(blank=True, null=True)),
                migrations.CreateModel(
                    name='AttendanceCarry',
                    fields=[
                        _ID,
                        ('local_date', models.DateField()),
                        ('settled_at', models.DateTimeField(blank=True, null=True)),
                        ('created_at', models.DateTimeField(db_default=django.db.models.functions.datetime.Now())),
                        ('company', _fk('empora.company', 'attendance_carries')),
                        ('employee', _fk('empora.employee', 'attendance_carries')),
                        ('from_period', _fk('empora.payrollperiod', 'attendance_carries')),
                        ('settled_run', _fk('empora.payrollrun', 'attendance_carries', blank=True, null=True)),
                    ],
                    options={'db_table': 'attendance_carry'},
                ),
                migrations.CreateModel(
                    name='AttendanceReopen',
                    fields=[
                        _ID,
                        ('reason', models.TextField()),
                        ('reopened_at', models.DateTimeField(db_default=django.db.models.functions.datetime.Now())),
                        ('relocked_at', models.DateTimeField(blank=True, null=True)),
                        ('company', _fk('empora.company', 'attendance_reopens')),
                        ('run', _fk('empora.payrollrun', 'attendance_reopens')),
                        ('employee', _fk('empora.employee', 'attendance_reopens')),
                        ('reopened_by', _fk('empora.appuser', 'attendance_reopens', blank=True, db_column='reopened_by',
                                            null=True)),
                    ],
                    options={'db_table': 'attendance_reopen'},
                ),
            ],
        ),
    ]
