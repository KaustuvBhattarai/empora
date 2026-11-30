"""
Standing stop pay (docs/rigo-parity/07-payroll-processing.md PP-5), as Rigo's Stop Payment.

pay_stop: an employee's pay stopped from a date (Leave of absence or Suspension, optionally from the career event that
recorded it), with its reason and note, whether the stopped days are taken off the service period, and the date pay
resumes. A stop waits for approval when the company has four-eyes on (status pending); once active, pay runs treat the
stopped days as days outside employment. Resumed and cancelled stops are kept (Rigo's History and Cancelled tabs).

Add-only and reversible.
"""
import django.db.models.deletion
import django.db.models.functions.datetime
from django.db import migrations, models

FORWARD = """
CREATE TABLE public.pay_stop (
    id uuid DEFAULT uuidv7() NOT NULL,
    company_id uuid NOT NULL,
    employee_id uuid NOT NULL,
    career_event_id uuid,
    category text NOT NULL,
    reason text NOT NULL,
    from_date date NOT NULL,
    to_date date,
    deduct_service boolean DEFAULT false NOT NULL,
    note text,
    status text DEFAULT 'active'::text NOT NULL,
    workflow_instance_id uuid,
    created_by uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    resumed_by uuid,
    resumed_at timestamp with time zone,
    cancel_reason text,
    cancelled_by uuid,
    cancelled_at timestamp with time zone,
    CONSTRAINT pay_stop_pkey PRIMARY KEY (id),
    CONSTRAINT pay_stop_category_check CHECK ((category = ANY (ARRAY['leave_of_absence'::text, 'suspension'::text]))),
    CONSTRAINT pay_stop_status_check CHECK ((status = ANY (ARRAY['pending'::text, 'active'::text, 'resumed'::text,
                                                                 'cancelled'::text, 'rejected'::text]))),
    CONSTRAINT pay_stop_reason_check CHECK ((length(btrim(reason)) >= 1)),
    CONSTRAINT pay_stop_dates_check CHECK (((to_date IS NULL) OR (to_date >= from_date))),
    CONSTRAINT pay_stop_resumed_check CHECK (((status <> 'resumed'::text) OR (to_date IS NOT NULL))),
    CONSTRAINT pay_stop_cancel_check CHECK (((status <> 'cancelled'::text) OR (length(btrim(COALESCE(cancel_reason, ''::text))) >= 1))),
    CONSTRAINT pay_stop_company_id_fkey FOREIGN KEY (company_id) REFERENCES public.company(id),
    CONSTRAINT pay_stop_employee_id_fkey FOREIGN KEY (employee_id) REFERENCES public.employee(id),
    CONSTRAINT pay_stop_career_event_id_fkey FOREIGN KEY (career_event_id) REFERENCES public.career_event(id),
    CONSTRAINT pay_stop_workflow_instance_id_fkey FOREIGN KEY (workflow_instance_id) REFERENCES public.workflow_instance(id),
    CONSTRAINT pay_stop_created_by_fkey FOREIGN KEY (created_by) REFERENCES public.app_user(id),
    CONSTRAINT pay_stop_resumed_by_fkey FOREIGN KEY (resumed_by) REFERENCES public.app_user(id),
    CONSTRAINT pay_stop_cancelled_by_fkey FOREIGN KEY (cancelled_by) REFERENCES public.app_user(id)
);
CREATE INDEX pay_stop_company_idx ON public.pay_stop USING btree (company_id, status);
CREATE INDEX pay_stop_employee_idx ON public.pay_stop USING btree (employee_id, from_date);
-- One stop waiting or in force without an end per employee.
CREATE UNIQUE INDEX pay_stop_one_open ON public.pay_stop USING btree (employee_id) WHERE (status = ANY (ARRAY['pending'::text, 'active'::text]));
"""

REVERSE = """
DROP TABLE public.pay_stop;
"""


def _user(name):
    return models.ForeignKey(blank=True, db_column=name, null=True, on_delete=django.db.models.deletion.DO_NOTHING, related_name='+',
                             to='empora.appuser')


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0112_pay_change_reason'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.CreateModel(
                    name='PayStop',
                    fields=[
                        ('id', models.UUIDField(db_default=models.Func(function='uuidv7', output_field=models.UUIDField()), primary_key=True, serialize=False)),
                        ('category', models.TextField(choices=[('leave_of_absence', 'Leave of absence'), ('suspension', 'Suspension')])),
                        ('reason', models.TextField()),
                        ('from_date', models.DateField()),
                        ('to_date', models.DateField(blank=True, null=True)),
                        ('deduct_service', models.BooleanField(db_default=False)),
                        ('note', models.TextField(blank=True, null=True)),
                        ('status', models.TextField(choices=[('pending', 'Pending'), ('active', 'Stopped'), ('resumed', 'Resumed'), ('cancelled', 'Cancelled'), ('rejected', 'Rejected')], db_default='active')),
                        ('created_at', models.DateTimeField(db_default=django.db.models.functions.datetime.Now())),
                        ('resumed_at', models.DateTimeField(blank=True, null=True)),
                        ('cancel_reason', models.TextField(blank=True, null=True)),
                        ('cancelled_at', models.DateTimeField(blank=True, null=True)),
                        ('company', models.ForeignKey(on_delete=django.db.models.deletion.DO_NOTHING, related_name='pay_stops', to='empora.company')),
                        ('employee', models.ForeignKey(on_delete=django.db.models.deletion.DO_NOTHING, related_name='pay_stops', to='empora.employee')),
                        ('career_event', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.DO_NOTHING, related_name='pay_stops', to='empora.careerevent')),
                        ('workflow_instance', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.DO_NOTHING, related_name='+', to='empora.workflowinstance')),
                        ('created_by', _user('created_by')),
                        ('resumed_by', _user('resumed_by')),
                        ('cancelled_by', _user('cancelled_by')),
                    ],
                    options={
                        'db_table': 'pay_stop',
                    },
                ),
            ],
        ),
    ]
