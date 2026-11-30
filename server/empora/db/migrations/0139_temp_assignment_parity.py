"""
Acting and deputation parity (CH-9), RigoHR's Acting Employees and Employees on Deputation.

employee_temp_assignment gains:
- reason, job_level (the acting level, a level name as employee.job_level), letter_no and file_id (the letter behind
  it), commute_days (deputation);
- workflow_instance_id: the approval of the appointment, when the company has an approval flow for acting or deputation;
- end_request: an early end or a cancellation waiting for that approval ({id, endDate, cancel, requestedBy,
  requestedAt}; the id is the approval's object);
- status 'pending' (waiting for approval) and 'declined'.
Reverse: pending and declined rows become cancelled.
"""
import django.db.models.deletion
from django.db import migrations, models

FORWARD = """
ALTER TABLE public.employee_temp_assignment
    ADD COLUMN reason text,
    ADD COLUMN job_level text,
    ADD COLUMN letter_no text,
    ADD COLUMN file_id uuid REFERENCES public.stored_file(id),
    ADD COLUMN commute_days smallint,
    ADD COLUMN workflow_instance_id uuid REFERENCES public.workflow_instance(id),
    ADD COLUMN end_request jsonb,
    ADD CONSTRAINT employee_temp_assignment_commute_days_check CHECK (((commute_days IS NULL) OR ((commute_days >= 0) AND (commute_days <= 366)))),
    DROP CONSTRAINT employee_temp_assignment_status_check,
    ADD CONSTRAINT employee_temp_assignment_status_check CHECK ((status = ANY (ARRAY['pending'::text, 'active'::text, 'ended'::text, 'cancelled'::text, 'declined'::text])));
"""

REVERSE = """
UPDATE public.employee_temp_assignment SET status = 'cancelled' WHERE status IN ('pending', 'declined');
ALTER TABLE public.employee_temp_assignment
    DROP CONSTRAINT employee_temp_assignment_status_check,
    ADD CONSTRAINT employee_temp_assignment_status_check CHECK ((status = ANY (ARRAY['active'::text, 'ended'::text, 'cancelled'::text]))),
    DROP CONSTRAINT employee_temp_assignment_commute_days_check,
    DROP COLUMN end_request,
    DROP COLUMN workflow_instance_id,
    DROP COLUMN commute_days,
    DROP COLUMN file_id,
    DROP COLUMN letter_no,
    DROP COLUMN job_level,
    DROP COLUMN reason;
"""

STATUS = [('pending', 'Waiting for approval'), ('active', 'Active'), ('ended', 'Ended'), ('cancelled', 'Cancelled'),
          ('declined', 'Declined')]


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0138_event_letters'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.AlterField('employeetempassignment', 'status', models.TextField(choices=STATUS, db_default='active')),
                migrations.AddField('employeetempassignment', 'reason', models.TextField(blank=True, null=True)),
                migrations.AddField('employeetempassignment', 'job_level', models.TextField(blank=True, null=True)),
                migrations.AddField('employeetempassignment', 'letter_no', models.TextField(blank=True, null=True)),
                migrations.AddField('employeetempassignment', 'file', models.ForeignKey(
                    blank=True, null=True, on_delete=django.db.models.deletion.DO_NOTHING,
                    related_name='employee_temp_assignments', to='empora.storedfile')),
                migrations.AddField('employeetempassignment', 'commute_days', models.SmallIntegerField(blank=True, null=True)),
                migrations.AddField('employeetempassignment', 'workflow_instance', models.ForeignKey(
                    blank=True, null=True, on_delete=django.db.models.deletion.DO_NOTHING,
                    related_name='employee_temp_assignments', to='empora.workflowinstance')),
                migrations.AddField('employeetempassignment', 'end_request', models.JSONField(blank=True, null=True)),
            ],
        ),
    ]
