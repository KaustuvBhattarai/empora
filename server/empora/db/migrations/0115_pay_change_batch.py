"""
Pay changes made for many employees at once under one approval (docs/rigo-parity/07-payroll-processing.md PP-14 and
08-payroll-setup.md PS-9), as Rigo's Mass Increment and "Assign this income to similar other employees, too".

pay_change_batch: one batch, either "assign" (heads given to similar employees, PS-9) or "increment" (one head
changed for many people, PP-14), with the head(s), how linked heads follow (recalculate or keep), the effective date,
reason and note, the filters used to find the people and the step reached (a draft is resumed where it was left).
Status: draft, pending (one approval for the whole batch), approved, rejected or cancelled.

pay_change_batch_row: the batch's employees with the amount before and after.

Add-only and reversible.
"""
import django.contrib.postgres.fields
import django.db.models.deletion
import django.db.models.functions.datetime
from django.db import migrations, models

FORWARD = """
CREATE TABLE public.pay_change_batch (
    id uuid DEFAULT uuidv7() NOT NULL,
    company_id uuid NOT NULL,
    kind text NOT NULL,
    codes text[] NOT NULL,
    linked_mode text,
    effective date,
    reason_code text,
    note text,
    filters jsonb DEFAULT '{}'::jsonb NOT NULL,
    step smallint DEFAULT 1 NOT NULL,
    status text DEFAULT 'draft'::text NOT NULL,
    workflow_instance_id uuid,
    created_by uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    decided_by uuid,
    decided_at timestamp with time zone,
    decision_reason text,
    CONSTRAINT pay_change_batch_pkey PRIMARY KEY (id),
    CONSTRAINT pay_change_batch_kind_check CHECK ((kind = ANY (ARRAY['assign'::text, 'increment'::text]))),
    CONSTRAINT pay_change_batch_codes_check CHECK ((cardinality(codes) >= 1)),
    CONSTRAINT pay_change_batch_linked_check CHECK (((linked_mode IS NULL) OR (linked_mode = ANY (ARRAY['recalculate'::text, 'keep'::text])))),
    CONSTRAINT pay_change_batch_status_check CHECK ((status = ANY (ARRAY['draft'::text, 'pending'::text, 'approved'::text,
                                                                         'rejected'::text, 'cancelled'::text]))),
    CONSTRAINT pay_change_batch_step_check CHECK (((step >= 1) AND (step <= 4))),
    CONSTRAINT pay_change_batch_company_id_fkey FOREIGN KEY (company_id) REFERENCES public.company(id),
    CONSTRAINT pay_change_batch_workflow_instance_id_fkey FOREIGN KEY (workflow_instance_id) REFERENCES public.workflow_instance(id),
    CONSTRAINT pay_change_batch_created_by_fkey FOREIGN KEY (created_by) REFERENCES public.app_user(id),
    CONSTRAINT pay_change_batch_decided_by_fkey FOREIGN KEY (decided_by) REFERENCES public.app_user(id)
);
CREATE INDEX pay_change_batch_company_idx ON public.pay_change_batch USING btree (company_id, status);

CREATE TABLE public.pay_change_batch_row (
    id uuid DEFAULT uuidv7() NOT NULL,
    batch_id uuid NOT NULL,
    employee_id uuid NOT NULL,
    before numeric(14,2),
    after numeric(14,2),
    CONSTRAINT pay_change_batch_row_pkey PRIMARY KEY (id),
    CONSTRAINT pay_change_batch_row_after_check CHECK (((after IS NULL) OR (after >= (0)::numeric))),
    CONSTRAINT pay_change_batch_row_batch_id_fkey FOREIGN KEY (batch_id) REFERENCES public.pay_change_batch(id) ON DELETE CASCADE,
    CONSTRAINT pay_change_batch_row_employee_id_fkey FOREIGN KEY (employee_id) REFERENCES public.employee(id),
    CONSTRAINT pay_change_batch_row_one UNIQUE (batch_id, employee_id)
);
CREATE INDEX pay_change_batch_row_employee_idx ON public.pay_change_batch_row USING btree (employee_id);
"""

REVERSE = """
DROP TABLE public.pay_change_batch_row;
DROP TABLE public.pay_change_batch;
"""


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0114_pay_stop_paid_back'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.CreateModel(
                    name='PayChangeBatch',
                    fields=[
                        ('id', models.UUIDField(db_default=models.Func(function='uuidv7', output_field=models.UUIDField()), primary_key=True,
                                                serialize=False)),
                        ('kind', models.TextField(choices=[('assign', 'Assign to similar employees'), ('increment', 'Mass increment')])),
                        ('codes', django.contrib.postgres.fields.ArrayField(base_field=models.TextField(), size=None)),
                        ('linked_mode', models.TextField(blank=True, choices=[('recalculate', 'Recalculate'), ('keep', 'Keep')], null=True)),
                        ('effective', models.DateField(blank=True, null=True)),
                        ('reason_code', models.TextField(blank=True, null=True)),
                        ('note', models.TextField(blank=True, null=True)),
                        ('filters', models.JSONField(db_default={})),
                        ('step', models.SmallIntegerField(db_default=1)),
                        ('status', models.TextField(choices=[('draft', 'Draft'), ('pending', 'Waiting'), ('approved', 'Approved'),
                                                             ('rejected', 'Rejected'), ('cancelled', 'Cancelled')], db_default='draft')),
                        ('created_at', models.DateTimeField(db_default=django.db.models.functions.datetime.Now())),
                        ('updated_at', models.DateTimeField(db_default=django.db.models.functions.datetime.Now())),
                        ('decided_at', models.DateTimeField(blank=True, null=True)),
                        ('decision_reason', models.TextField(blank=True, null=True)),
                        ('company', models.ForeignKey(on_delete=django.db.models.deletion.DO_NOTHING, related_name='pay_change_batches',
                                                      to='empora.company')),
                        ('workflow_instance', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.DO_NOTHING,
                                                                related_name='+', to='empora.workflowinstance')),
                        ('created_by', models.ForeignKey(blank=True, db_column='created_by', null=True,
                                                         on_delete=django.db.models.deletion.DO_NOTHING, related_name='+', to='empora.appuser')),
                        ('decided_by', models.ForeignKey(blank=True, db_column='decided_by', null=True,
                                                         on_delete=django.db.models.deletion.DO_NOTHING, related_name='+', to='empora.appuser')),
                    ],
                    options={'db_table': 'pay_change_batch'},
                ),
                migrations.CreateModel(
                    name='PayChangeBatchRow',
                    fields=[
                        ('id', models.UUIDField(db_default=models.Func(function='uuidv7', output_field=models.UUIDField()), primary_key=True,
                                                serialize=False)),
                        ('before', models.DecimalField(blank=True, decimal_places=2, max_digits=14, null=True)),
                        ('after', models.DecimalField(blank=True, decimal_places=2, max_digits=14, null=True)),
                        ('batch', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='rows', to='empora.paychangebatch')),
                        ('employee', models.ForeignKey(on_delete=django.db.models.deletion.DO_NOTHING, related_name='+', to='empora.employee')),
                    ],
                    options={'db_table': 'pay_change_batch_row', 'unique_together': {('batch', 'employee')}},
                ),
            ],
        ),
    ]
