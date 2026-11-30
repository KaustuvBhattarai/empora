"""
Mass events (EV-16), RigoHR's Mass Events: one career event (a position change or a transfer) for many employees.

career_batch: the kind, reason and effective date, and its status: draft (editable), pending (waiting for a second HR
user, maker-checker on), applied (every row recorded as a career event, applied on the date), declined or cancelled.
submitted_by/submitted_at and decided_by/decided_at say who sent it and who decided it, and when.

career_batch_row: one employee each (once per batch), with the event details (as a career event's details), a note,
a document (stored_file) and, once applied, the career event it became.
Reversible (both tables are dropped).
"""
from django.db import migrations, models

FORWARD = """
CREATE TABLE public.career_batch (
    id uuid DEFAULT uuidv7() NOT NULL,
    company_id uuid NOT NULL,
    kind text NOT NULL,
    reason text,
    effective_date date NOT NULL,
    status text DEFAULT 'draft'::text NOT NULL,
    created_by uuid,
    submitted_by uuid,
    submitted_at timestamp with time zone,
    decided_by uuid,
    decided_at timestamp with time zone,
    decision_reason text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT career_batch_pkey PRIMARY KEY (id),
    CONSTRAINT career_batch_status_check
        CHECK ((status = ANY (ARRAY['draft'::text, 'pending'::text, 'applied'::text, 'declined'::text, 'cancelled'::text]))),
    CONSTRAINT career_batch_company_id_fkey FOREIGN KEY (company_id) REFERENCES public.company(id),
    CONSTRAINT career_batch_created_by_fkey FOREIGN KEY (created_by) REFERENCES public.app_user(id),
    CONSTRAINT career_batch_submitted_by_fkey FOREIGN KEY (submitted_by) REFERENCES public.app_user(id),
    CONSTRAINT career_batch_decided_by_fkey FOREIGN KEY (decided_by) REFERENCES public.app_user(id)
);
CREATE INDEX career_batch_company_idx ON public.career_batch USING btree (company_id, created_at DESC);

CREATE TABLE public.career_batch_row (
    id uuid DEFAULT uuidv7() NOT NULL,
    batch_id uuid NOT NULL,
    employee_id uuid NOT NULL,
    details jsonb DEFAULT '{}'::jsonb NOT NULL,
    note text,
    file_id uuid,
    event_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT career_batch_row_pkey PRIMARY KEY (id),
    CONSTRAINT career_batch_row_employee_once UNIQUE (batch_id, employee_id),
    CONSTRAINT career_batch_row_batch_id_fkey FOREIGN KEY (batch_id) REFERENCES public.career_batch(id) ON DELETE CASCADE,
    CONSTRAINT career_batch_row_employee_id_fkey FOREIGN KEY (employee_id) REFERENCES public.employee(id),
    CONSTRAINT career_batch_row_file_id_fkey FOREIGN KEY (file_id) REFERENCES public.stored_file(id),
    CONSTRAINT career_batch_row_event_id_fkey FOREIGN KEY (event_id) REFERENCES public.career_event(id)
);
CREATE INDEX career_batch_row_employee_idx ON public.career_batch_row USING btree (employee_id);
"""

REVERSE = """
DROP TABLE public.career_batch_row;
DROP TABLE public.career_batch;
"""

UUID7 = models.Func(function='uuidv7', output_field=models.UUIDField())
STATUS = [('draft', 'Draft'), ('pending', 'Pending'), ('applied', 'Applied'), ('declined', 'Declined'), ('cancelled', 'Cancelled')]


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0135_approver_change'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.CreateModel(
                    name='CareerBatch',
                    fields=[
                        ('id', models.UUIDField(db_default=UUID7, primary_key=True, serialize=False)),
                        ('kind', models.TextField()),
                        ('reason', models.TextField(blank=True, null=True)),
                        ('effective_date', models.DateField()),
                        ('status', models.TextField(choices=STATUS, db_default='draft')),
                        ('submitted_at', models.DateTimeField(blank=True, null=True)),
                        ('decided_at', models.DateTimeField(blank=True, null=True)),
                        ('decision_reason', models.TextField(blank=True, null=True)),
                        ('created_at', models.DateTimeField(db_default=models.functions.Now())),
                        ('updated_at', models.DateTimeField(db_default=models.functions.Now())),
                        ('company', models.ForeignKey(on_delete=models.DO_NOTHING, related_name='career_batches', to='empora.company')),
                        ('created_by', models.ForeignKey(blank=True, db_column='created_by', null=True, on_delete=models.DO_NOTHING,
                                                         related_name='career_batches_as_created_by', to='empora.appuser')),
                        ('submitted_by', models.ForeignKey(blank=True, db_column='submitted_by', null=True, on_delete=models.DO_NOTHING,
                                                           related_name='career_batches_as_submitted_by', to='empora.appuser')),
                        ('decided_by', models.ForeignKey(blank=True, db_column='decided_by', null=True, on_delete=models.DO_NOTHING,
                                                         related_name='career_batches_as_decided_by', to='empora.appuser')),
                    ],
                    options={'db_table': 'career_batch'},
                ),
                migrations.CreateModel(
                    name='CareerBatchRow',
                    fields=[
                        ('id', models.UUIDField(db_default=UUID7, primary_key=True, serialize=False)),
                        ('details', models.JSONField(db_default={})),
                        ('note', models.TextField(blank=True, null=True)),
                        ('created_at', models.DateTimeField(db_default=models.functions.Now())),
                        ('batch', models.ForeignKey(on_delete=models.DO_NOTHING, related_name='rows', to='empora.careerbatch')),
                        ('employee', models.ForeignKey(on_delete=models.DO_NOTHING, related_name='career_batch_rows', to='empora.employee')),
                        ('file', models.ForeignKey(blank=True, null=True, on_delete=models.DO_NOTHING, related_name='career_batch_rows',
                                                   to='empora.storedfile')),
                        ('event', models.ForeignKey(blank=True, null=True, on_delete=models.DO_NOTHING, related_name='career_batch_rows',
                                                    to='empora.careerevent')),
                    ],
                    options={'db_table': 'career_batch_row'},
                ),
            ],
        ),
    ]
