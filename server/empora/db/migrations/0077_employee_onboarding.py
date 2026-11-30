"""
Employee self-onboarding (people/onboarding.py): a new employee fills in what HR has not, uploads the required
documents and a passport-size photo, and only then reaches the app.

employee_onboarding: one row per employee who is (or was) asked to onboard. `pending` gates their sign-in (core/api.py
IsSignedIn); `submitted` means every required item is in, some as change requests waiting for HR; `complete` once HR has
approved them; `waived` when HR excused the whole onboarding, with a reason. The steps' answers wait in `draft_enc`
(field-cipher encrypted JSON: PAN, bank and ID numbers stay encrypted) until the employee submits; `waived` holds the
single items HR excused, `request_ids` the change requests the submission made.

No row is created here, so no existing account is gated. The citizenship certificate becomes a required document
category, the default the onboarding settings start from (HR switches it off under Documents).

Depends on 0048 as well, so the branch has one leaf after the integration merge.
"""
import django.db.models.deletion
import django.db.models.functions.datetime
from django.db import migrations, models

FORWARD = """
CREATE TABLE public.employee_onboarding (
    id uuid DEFAULT uuidv7() NOT NULL,
    company_id uuid NOT NULL,
    employee_id uuid NOT NULL,
    status text DEFAULT 'pending'::text NOT NULL,
    required_snapshot jsonb DEFAULT '[]'::jsonb NOT NULL,
    draft_enc bytea,
    waived jsonb DEFAULT '{}'::jsonb NOT NULL,
    request_ids jsonb DEFAULT '[]'::jsonb NOT NULL,
    started_by uuid,
    started_at timestamp with time zone DEFAULT now() NOT NULL,
    submitted_at timestamp with time zone,
    completed_at timestamp with time zone,
    waived_by uuid,
    waived_at timestamp with time zone,
    waive_reason text,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT employee_onboarding_pkey PRIMARY KEY (id),
    CONSTRAINT employee_onboarding_employee_key UNIQUE (employee_id),
    CONSTRAINT employee_onboarding_status_check CHECK ((status = ANY (ARRAY['pending'::text, 'submitted'::text, 'complete'::text, 'waived'::text]))),
    CONSTRAINT employee_onboarding_waive_reason_check CHECK ((length(waive_reason) <= 500)),
    CONSTRAINT employee_onboarding_company_id_fkey FOREIGN KEY (company_id) REFERENCES public.company(id),
    CONSTRAINT employee_onboarding_employee_id_fkey FOREIGN KEY (employee_id) REFERENCES public.employee(id),
    CONSTRAINT employee_onboarding_started_by_fkey FOREIGN KEY (started_by) REFERENCES public.app_user(id),
    CONSTRAINT employee_onboarding_waived_by_fkey FOREIGN KEY (waived_by) REFERENCES public.app_user(id)
);
CREATE INDEX employee_onboarding_company_status_idx ON public.employee_onboarding USING btree (company_id, status);
UPDATE public.document_category SET required = true WHERE code = 'citizenship';
"""

REVERSE = """
DROP TABLE public.employee_onboarding;
"""


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0076_document_category_required'),
        ('empora', '0048_employee_tax_mode'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.CreateModel(
                    name='EmployeeOnboarding',
                    fields=[
                        ('id', models.UUIDField(db_default=models.Func(function='uuidv7', output_field=models.UUIDField()), primary_key=True, serialize=False)),
                        ('status', models.TextField(choices=[('pending', 'Pending'), ('submitted', 'Submitted'), ('complete', 'Complete'), ('waived', 'Waived')], db_default='pending')),
                        ('required_snapshot', models.JSONField(db_default=[])),
                        ('draft_enc', models.BinaryField(blank=True, null=True)),
                        ('waived', models.JSONField(db_default={})),
                        ('request_ids', models.JSONField(db_default=[])),
                        ('started_at', models.DateTimeField(db_default=django.db.models.functions.datetime.Now())),
                        ('submitted_at', models.DateTimeField(blank=True, null=True)),
                        ('completed_at', models.DateTimeField(blank=True, null=True)),
                        ('waived_at', models.DateTimeField(blank=True, null=True)),
                        ('waive_reason', models.TextField(blank=True, null=True)),
                        ('updated_at', models.DateTimeField(db_default=django.db.models.functions.datetime.Now())),
                        ('company', models.ForeignKey(on_delete=django.db.models.deletion.DO_NOTHING, related_name='employee_onboardings', to='empora.company')),
                        ('employee', models.OneToOneField(on_delete=django.db.models.deletion.DO_NOTHING, related_name='onboarding', to='empora.employee')),
                        ('started_by', models.ForeignKey(blank=True, db_column='started_by', null=True, on_delete=django.db.models.deletion.DO_NOTHING, related_name='employee_onboardings_as_started_by', to='empora.appuser')),
                        ('waived_by', models.ForeignKey(blank=True, db_column='waived_by', null=True, on_delete=django.db.models.deletion.DO_NOTHING, related_name='employee_onboardings_as_waived_by', to='empora.appuser')),
                    ],
                    options={
                        'db_table': 'employee_onboarding',
                    },
                ),
            ],
        ),
    ]
