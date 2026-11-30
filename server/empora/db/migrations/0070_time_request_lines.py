"""
Time requests with a check-in and a check-out on several days (docs/rigo-parity/04-attendance-time.md AT-6), as
RigoHR's Time Request and Assign Time screens keep them.

* regularisation_line: one day of a missed-punch request, with the requested check-in and check-out (the check-out
  may fall on the next day), a note for each, the device check-in and check-out recorded when the request was made,
  and the punches the approval wrote. A request has at most one line per day.
* regularisation_request.initiated_by: who started the request, as RigoHR's "Initiated By" column: 'self' (the
  employee), 'manager' (someone filed it for them and it follows their approval chain) or 'admin' (HR assigned it; it
  is approved without the chain).
* attendance_change_request.kind gains 'time_request': an HR assignment past the day's limits for hand-entered
  attendance waits there for a second HR user, like a manual punch. It follows 0070_insurance_policy, whose chain
  (0054_void_punch, 0060_employee_attendance_rule) rewrote the same check, and keeps the kinds they added.

Existing missed-punch requests get their one line from punch_time and punch_direction. initiated_by is 'self' where
the person who filed it works as that employee, 'admin' where HR filed it for someone and it was approved at once
('fixed by HR on behalf of the employee'), and 'manager' for the rest. Add-only. Reversible.
"""
import django.db.models.deletion
from django.db import migrations, models

FORWARD = """
ALTER TABLE public.regularisation_request ADD COLUMN initiated_by text DEFAULT 'self'::text NOT NULL;
ALTER TABLE public.regularisation_request ADD CONSTRAINT regularisation_request_initiated_by_check
    CHECK ((initiated_by = ANY (ARRAY['self'::text, 'manager'::text, 'admin'::text])));

CREATE TABLE public.regularisation_line (
    id uuid DEFAULT uuidv7() NOT NULL,
    request_id uuid NOT NULL,
    local_date date NOT NULL,
    in_time timestamp with time zone,
    out_time timestamp with time zone,
    in_note text,
    out_note text,
    device_in timestamp with time zone,
    device_out timestamp with time zone,
    in_punch_id uuid,
    out_punch_id uuid,
    CONSTRAINT regularisation_line_pkey PRIMARY KEY (id),
    CONSTRAINT regularisation_line_time_check CHECK (((in_time IS NOT NULL) OR (out_time IS NOT NULL))),
    CONSTRAINT regularisation_line_order_check CHECK (((in_time IS NULL) OR (out_time IS NULL) OR (out_time > in_time))),
    CONSTRAINT regularisation_line_request_id_fkey FOREIGN KEY (request_id) REFERENCES public.regularisation_request(id)
        ON DELETE CASCADE
);
CREATE UNIQUE INDEX regularisation_line_day_key ON public.regularisation_line USING btree (request_id, local_date);
CREATE INDEX regularisation_line_date_idx ON public.regularisation_line USING btree (local_date);

INSERT INTO public.regularisation_line (request_id, local_date, in_time, out_time, in_punch_id, out_punch_id)
SELECT r.id, r.local_date,
       CASE WHEN r.punch_direction = 'in' THEN r.punch_time END,
       CASE WHEN r.punch_direction = 'out' THEN r.punch_time END,
       CASE WHEN r.punch_direction = 'in' THEN r.resulting_punch_id END,
       CASE WHEN r.punch_direction = 'out' THEN r.resulting_punch_id END
  FROM public.regularisation_request r
 WHERE r.kind = 'missed_punch' AND r.punch_time IS NOT NULL AND r.punch_direction IS NOT NULL;

UPDATE public.regularisation_request r SET initiated_by = 'manager'
 WHERE r.created_by IS NOT NULL
   AND NOT EXISTS (SELECT 1 FROM public.app_user u WHERE u.id = r.created_by AND u.employee_id = r.employee_id)
   AND NOT EXISTS (SELECT 1 FROM public.company_membership m WHERE m.user_id = r.created_by AND m.employee_id = r.employee_id);
UPDATE public.regularisation_request r SET initiated_by = 'admin'
 WHERE r.initiated_by = 'manager' AND r.kind = 'missed_punch'
   AND EXISTS (SELECT 1 FROM public.approval_action a WHERE a.instance_id = r.workflow_instance_id
                  AND a.actor_id = r.created_by AND a.reason = 'fixed by HR on behalf of the employee');

ALTER TABLE public.attendance_change_request DROP CONSTRAINT attendance_change_request_kind_check;
ALTER TABLE public.attendance_change_request ADD CONSTRAINT attendance_change_request_kind_check
    CHECK ((kind = ANY (ARRAY['manual_punch'::text, 'upload'::text, 'void_punch'::text, 'rules_import'::text,
                              'time_request'::text])));
"""

REVERSE = """
DELETE FROM public.attendance_change_request WHERE kind = 'time_request';
ALTER TABLE public.attendance_change_request DROP CONSTRAINT attendance_change_request_kind_check;
ALTER TABLE public.attendance_change_request ADD CONSTRAINT attendance_change_request_kind_check
    CHECK ((kind = ANY (ARRAY['manual_punch'::text, 'upload'::text, 'void_punch'::text, 'rules_import'::text])));
DROP TABLE public.regularisation_line;
ALTER TABLE public.regularisation_request DROP CONSTRAINT regularisation_request_initiated_by_check;
ALTER TABLE public.regularisation_request DROP COLUMN initiated_by;
"""


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0046_placeholder_sign_in_domain'),
        ('empora', '0070_insurance_policy'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.AddField(
                    model_name='regularisationrequest',
                    name='initiated_by',
                    field=models.TextField(choices=[('self', 'Self'), ('manager', 'Manager'), ('admin', 'Admin')],
                                           db_default='self'),
                ),
                migrations.AlterField(
                    model_name='attendancechangerequest',
                    name='kind',
                    field=models.TextField(choices=[('manual_punch', 'Manual punch'), ('upload', 'Attendance upload'),
                                                    ('void_punch', 'Remove punch'),
                                                    ('rules_import', 'Attendance rules import'),
                                                    ('time_request', 'Assigned time')]),
                ),
                migrations.CreateModel(
                    name='RegularisationLine',
                    fields=[
                        ('id', models.UUIDField(db_default=models.Func(function='uuidv7', output_field=models.UUIDField()), primary_key=True, serialize=False)),
                        ('local_date', models.DateField()),
                        ('in_time', models.DateTimeField(blank=True, null=True)),
                        ('out_time', models.DateTimeField(blank=True, null=True)),
                        ('in_note', models.TextField(blank=True, null=True)),
                        ('out_note', models.TextField(blank=True, null=True)),
                        ('device_in', models.DateTimeField(blank=True, null=True)),
                        ('device_out', models.DateTimeField(blank=True, null=True)),
                        ('in_punch_id', models.UUIDField(blank=True, null=True)),
                        ('out_punch_id', models.UUIDField(blank=True, null=True)),
                        ('request', models.ForeignKey(on_delete=django.db.models.deletion.DO_NOTHING, related_name='lines', to='empora.regularisationrequest')),
                    ],
                    options={
                        'db_table': 'regularisation_line',
                    },
                ),
            ],
        ),
    ]
