"""
The manual attendance record (AT-21): manual_attendance_month, one row per employee and BS month for the people whose
ATT Mode is Manual (employee_attendance_rule.attendance_mode): Deducted days, the optional Present, Paid leave, Unpaid
leave and Absent days, and overtime minutes by overtime type (jsonb, type id -> minutes).

Add-only and reversible.
"""
import django.db.models.deletion
import django.db.models.functions.datetime
from django.db import migrations, models

FORWARD = r"""
CREATE TABLE public.manual_attendance_month (
    id uuid DEFAULT uuidv7() NOT NULL,
    employee_id uuid NOT NULL,
    bs_year smallint NOT NULL,
    bs_month smallint NOT NULL,
    deducted_days numeric(5,2) DEFAULT 0 NOT NULL,
    present_days numeric(5,2) DEFAULT 0 NOT NULL,
    paid_leave_days numeric(5,2) DEFAULT 0 NOT NULL,
    unpaid_leave_days numeric(5,2) DEFAULT 0 NOT NULL,
    absent_days numeric(5,2) DEFAULT 0 NOT NULL,
    ot_minutes jsonb DEFAULT '{}'::jsonb NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_by uuid,
    CONSTRAINT manual_attendance_month_pkey PRIMARY KEY (id),
    CONSTRAINT manual_attendance_month_key UNIQUE (employee_id, bs_year, bs_month),
    CONSTRAINT manual_attendance_month_month_check CHECK ((bs_month BETWEEN 1 AND 12)),
    CONSTRAINT manual_attendance_month_days_check CHECK ((deducted_days >= 0 AND deducted_days <= 32
        AND present_days >= 0 AND paid_leave_days >= 0 AND unpaid_leave_days >= 0 AND absent_days >= 0)),
    CONSTRAINT manual_attendance_month_employee_id_fkey FOREIGN KEY (employee_id) REFERENCES public.employee(id),
    CONSTRAINT manual_attendance_month_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES public.app_user(id)
);
"""

REVERSE = r"""
DROP TABLE public.manual_attendance_month;
"""

NOW = django.db.models.functions.datetime.Now
FK = django.db.models.deletion.DO_NOTHING


def _days():
    return models.DecimalField(db_default=0, decimal_places=2, max_digits=5)


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0062_notification_template'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.CreateModel(
                    name='ManualAttendanceMonth',
                    fields=[
                        ('id', models.UUIDField(db_default=models.Func(function='uuidv7', output_field=models.UUIDField()), primary_key=True, serialize=False)),
                        ('bs_year', models.SmallIntegerField()),
                        ('bs_month', models.SmallIntegerField()),
                        ('deducted_days', _days()),
                        ('present_days', _days()),
                        ('paid_leave_days', _days()),
                        ('unpaid_leave_days', _days()),
                        ('absent_days', _days()),
                        ('ot_minutes', models.JSONField(db_default={})),
                        ('created_at', models.DateTimeField(db_default=NOW())),
                        ('updated_at', models.DateTimeField(db_default=NOW())),
                        ('employee', models.ForeignKey(on_delete=FK, related_name='manual_attendance_months', to='empora.employee')),
                        ('updated_by', models.ForeignKey(blank=True, db_column='updated_by', null=True, on_delete=FK, related_name='+', to='empora.appuser')),
                    ],
                    options={'db_table': 'manual_attendance_month', 'unique_together': {('employee', 'bs_year', 'bs_month')}},
                ),
            ],
        ),
    ]
