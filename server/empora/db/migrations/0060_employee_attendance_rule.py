"""
Per-employee attendance rules as Rigo's Attendance Permission and Rules (AT-10):

* employee_attendance_rule: one row per employee. ATT Mode (auto or manual), the check-in channels (web, mobile,
  field; NULL follows the company default, which allows them), forced geofencing, saving the location, no late
  reminder (Rigo "No Late E-Mail"), skip in attendance reports, no absent deduction, skip late penalty, and the day and
  month grace minutes for check-in and check-out (NULL follows the late penalty policy).
* attendance_change_request.kind gains 'rules_import': a rules import past the second-approval limits waits for a
  second HR user, as an attendance upload does.

Add-only and reversible (going back drops the table and refuses while a rules import request exists).
"""
import django.db.models.deletion
import django.db.models.functions.datetime
from django.db import migrations, models

FORWARD = r"""
CREATE TABLE public.employee_attendance_rule (
    employee_id uuid NOT NULL,
    attendance_mode text DEFAULT 'auto'::text NOT NULL,
    web_clock_in boolean,
    mobile_clock_in boolean,
    field_clock_in boolean,
    force_geofence boolean DEFAULT false NOT NULL,
    save_location boolean DEFAULT false NOT NULL,
    no_late_reminder boolean DEFAULT false NOT NULL,
    skip_in_reports boolean DEFAULT false NOT NULL,
    no_absent_deduction boolean DEFAULT false NOT NULL,
    skip_late_penalty boolean DEFAULT false NOT NULL,
    day_grace_in_min smallint,
    day_grace_out_min smallint,
    month_grace_in_min smallint,
    month_grace_out_min smallint,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_by uuid,
    CONSTRAINT employee_attendance_rule_pkey PRIMARY KEY (employee_id),
    CONSTRAINT employee_attendance_rule_mode_check CHECK ((attendance_mode = ANY (ARRAY['auto'::text, 'manual'::text]))),
    CONSTRAINT employee_attendance_rule_grace_check CHECK (
        (day_grace_in_min IS NULL OR day_grace_in_min BETWEEN 0 AND 240)
        AND (day_grace_out_min IS NULL OR day_grace_out_min BETWEEN 0 AND 240)
        AND (month_grace_in_min IS NULL OR month_grace_in_min BETWEEN 0 AND 3000)
        AND (month_grace_out_min IS NULL OR month_grace_out_min BETWEEN 0 AND 3000)),
    CONSTRAINT employee_attendance_rule_employee_id_fkey FOREIGN KEY (employee_id) REFERENCES public.employee(id),
    CONSTRAINT employee_attendance_rule_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES public.app_user(id)
);

ALTER TABLE public.attendance_change_request DROP CONSTRAINT attendance_change_request_kind_check;
ALTER TABLE public.attendance_change_request ADD CONSTRAINT attendance_change_request_kind_check
    CHECK ((kind = ANY (ARRAY['manual_punch'::text, 'upload'::text, 'void_punch'::text, 'rules_import'::text])));
"""

REVERSE = r"""
ALTER TABLE public.attendance_change_request DROP CONSTRAINT attendance_change_request_kind_check;
ALTER TABLE public.attendance_change_request ADD CONSTRAINT attendance_change_request_kind_check
    CHECK ((kind = ANY (ARRAY['manual_punch'::text, 'upload'::text, 'void_punch'::text])));
DROP TABLE public.employee_attendance_rule;
"""

NOW = django.db.models.functions.datetime.Now


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0048_employee_tax_mode'),
        # The kind check below keeps 0054's 'void_punch'.
        ('empora', '0054_void_punch'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.CreateModel(
                    name='EmployeeAttendanceRule',
                    fields=[
                        ('employee', models.OneToOneField(on_delete=django.db.models.deletion.DO_NOTHING, primary_key=True, related_name='attendance_rule', serialize=False, to='empora.employee')),
                        ('attendance_mode', models.TextField(choices=[('auto', 'Auto'), ('manual', 'Manual')], db_default='auto')),
                        ('web_clock_in', models.BooleanField(blank=True, null=True)),
                        ('mobile_clock_in', models.BooleanField(blank=True, null=True)),
                        ('field_clock_in', models.BooleanField(blank=True, null=True)),
                        ('force_geofence', models.BooleanField(db_default=False)),
                        ('save_location', models.BooleanField(db_default=False)),
                        ('no_late_reminder', models.BooleanField(db_default=False)),
                        ('skip_in_reports', models.BooleanField(db_default=False)),
                        ('no_absent_deduction', models.BooleanField(db_default=False)),
                        ('skip_late_penalty', models.BooleanField(db_default=False)),
                        ('day_grace_in_min', models.SmallIntegerField(blank=True, null=True)),
                        ('day_grace_out_min', models.SmallIntegerField(blank=True, null=True)),
                        ('month_grace_in_min', models.SmallIntegerField(blank=True, null=True)),
                        ('month_grace_out_min', models.SmallIntegerField(blank=True, null=True)),
                        ('updated_at', models.DateTimeField(db_default=NOW())),
                        ('updated_by', models.ForeignKey(blank=True, db_column='updated_by', null=True, on_delete=django.db.models.deletion.DO_NOTHING, related_name='+', to='empora.appuser')),
                    ],
                    options={'db_table': 'employee_attendance_rule'},
                ),
                migrations.AlterField(
                    model_name='attendancechangerequest', name='kind',
                    field=models.TextField(choices=[('manual_punch', 'Manual punch'), ('upload', 'Attendance upload'),
                                                    ('void_punch', 'Remove punch'),
                                                    ('rules_import', 'Attendance rules import')]),
                ),
            ],
        ),
    ]
