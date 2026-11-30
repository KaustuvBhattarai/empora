"""
Leave balance entered by HR on the employee record (docs/rigo-parity/01-core-hr-people.md CH-23), as Rigo's Profile ›
Leave › Add Leave Balance: with people.policy.makerChecker on, the entry waits here for another HR user, and the
approval posts the ledger row (ledger_id). Without four-eyes the ledger row is posted at once, as before.
"""
import django.db.models.deletion
import django.db.models.functions.datetime
from django.db import migrations, models

FORWARD = """
CREATE TABLE public.leave_adjustment_request (
    id uuid DEFAULT uuidv7() NOT NULL PRIMARY KEY,
    company_id uuid NOT NULL REFERENCES public.company(id),
    employee_id uuid NOT NULL REFERENCES public.employee(id),
    leave_type_id uuid NOT NULL REFERENCES public.leave_type(id),
    delta_days numeric(9,3) NOT NULL,
    kind text NOT NULL,
    effective_date date NOT NULL,
    note text NOT NULL,
    status text DEFAULT 'pending' NOT NULL,
    workflow_instance_id uuid REFERENCES public.workflow_instance(id),
    ledger_id uuid REFERENCES public.leave_ledger(id),
    created_by uuid NOT NULL REFERENCES public.app_user(id),
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    decided_by uuid REFERENCES public.app_user(id),
    decided_at timestamp with time zone,
    decision_reason text,
    CONSTRAINT leave_adjustment_request_days_check CHECK ((delta_days <> (0)::numeric)),
    CONSTRAINT leave_adjustment_request_status_check CHECK ((status = ANY (ARRAY['pending'::text, 'approved'::text,
                                                                                 'rejected'::text, 'cancelled'::text])))
);
CREATE INDEX leave_adjustment_request_employee_idx ON public.leave_adjustment_request USING btree (employee_id, created_at DESC);
"""

REVERSE = """
DROP TABLE public.leave_adjustment_request;
"""


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0119_pay_reset_rule'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.CreateModel(
                    name='LeaveAdjustmentRequest',
                    fields=[
                        ('id', models.UUIDField(db_default=models.Func(function='uuidv7', output_field=models.UUIDField()), primary_key=True,
                                                serialize=False)),
                        ('delta_days', models.DecimalField(decimal_places=3, max_digits=9)),
                        ('kind', models.TextField()),
                        ('effective_date', models.DateField()),
                        ('note', models.TextField()),
                        ('status', models.TextField(choices=[('pending', 'Pending'), ('approved', 'Approved'), ('rejected', 'Rejected'),
                                                             ('cancelled', 'Cancelled')], db_default='pending')),
                        ('created_at', models.DateTimeField(db_default=django.db.models.functions.datetime.Now())),
                        ('decided_at', models.DateTimeField(blank=True, null=True)),
                        ('decision_reason', models.TextField(blank=True, null=True)),
                        ('company', models.ForeignKey(on_delete=django.db.models.deletion.DO_NOTHING, related_name='+', to='empora.company')),
                        ('employee', models.ForeignKey(on_delete=django.db.models.deletion.DO_NOTHING, related_name='+', to='empora.employee')),
                        ('leave_type', models.ForeignKey(on_delete=django.db.models.deletion.DO_NOTHING, related_name='+',
                                                         to='empora.leavetype')),
                        ('workflow_instance', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.DO_NOTHING,
                                                                related_name='+', to='empora.workflowinstance')),
                        ('ledger', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.DO_NOTHING, related_name='+',
                                                     to='empora.leaveledger')),
                        ('created_by', models.ForeignKey(db_column='created_by', on_delete=django.db.models.deletion.DO_NOTHING,
                                                         related_name='+', to='empora.appuser')),
                        ('decided_by', models.ForeignKey(blank=True, db_column='decided_by', null=True,
                                                         on_delete=django.db.models.deletion.DO_NOTHING, related_name='+',
                                                         to='empora.appuser')),
                    ],
                    options={'db_table': 'leave_adjustment_request'},
                ),
            ],
        ),
    ]
