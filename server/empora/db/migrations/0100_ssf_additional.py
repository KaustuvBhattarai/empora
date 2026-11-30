"""
Additional SSF (docs/rigo-parity/07-payroll-processing.md PP-3): a voluntary monthly amount an employee pays into SSF
on top of the 11% of Basic, from a BS month, and the employee's requests to start, change or stop it (approved through
the approvals inbox, request type ssf_additional).

ssf_additional: one row per amount and span of months (to_* null: open-ended); a change from a month closes the
previous row the month before. ssf_additional_request: what the employee asked for, its decision and workflow.

No data changes.
"""
import django.db.models.deletion
import django.db.models.functions.datetime
from django.db import migrations, models

FORWARD = """
CREATE TABLE public.ssf_additional_request (
    id uuid DEFAULT uuidv7() NOT NULL,
    company_id uuid NOT NULL,
    employee_id uuid NOT NULL,
    amount numeric(14,2) NOT NULL,
    from_bs_year smallint NOT NULL,
    from_bs_month smallint NOT NULL,
    note text,
    status text DEFAULT 'pending'::text NOT NULL,
    workflow_instance_id uuid,
    created_by uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    decided_by uuid,
    decided_at timestamp with time zone,
    decision_note text,
    CONSTRAINT ssf_additional_request_pkey PRIMARY KEY (id),
    CONSTRAINT ssf_additional_request_amount_check CHECK ((amount >= (0)::numeric)),
    CONSTRAINT ssf_additional_request_month_check CHECK (((from_bs_month >= 1) AND (from_bs_month <= 12))),
    CONSTRAINT ssf_additional_request_status_check CHECK ((status = ANY (ARRAY['pending'::text, 'approved'::text, 'rejected'::text, 'cancelled'::text]))),
    CONSTRAINT ssf_additional_request_company_id_fkey FOREIGN KEY (company_id) REFERENCES public.company(id),
    CONSTRAINT ssf_additional_request_employee_id_fkey FOREIGN KEY (employee_id) REFERENCES public.employee(id),
    CONSTRAINT ssf_additional_request_created_by_fkey FOREIGN KEY (created_by) REFERENCES public.app_user(id),
    CONSTRAINT ssf_additional_request_decided_by_fkey FOREIGN KEY (decided_by) REFERENCES public.app_user(id)
);
CREATE INDEX ssf_additional_request_employee_idx ON public.ssf_additional_request USING btree (employee_id, created_at);
CREATE TABLE public.ssf_additional (
    id uuid DEFAULT uuidv7() NOT NULL,
    company_id uuid NOT NULL,
    employee_id uuid NOT NULL,
    amount numeric(14,2) NOT NULL,
    from_bs_year smallint NOT NULL,
    from_bs_month smallint NOT NULL,
    to_bs_year smallint,
    to_bs_month smallint,
    state text DEFAULT 'active'::text NOT NULL,
    request_id uuid,
    note text,
    created_by uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ssf_additional_pkey PRIMARY KEY (id),
    CONSTRAINT ssf_additional_amount_check CHECK ((amount > (0)::numeric)),
    CONSTRAINT ssf_additional_month_check CHECK (((from_bs_month >= 1) AND (from_bs_month <= 12)
        AND ((to_bs_month IS NULL) OR ((to_bs_month >= 1) AND (to_bs_month <= 12))))),
    CONSTRAINT ssf_additional_to_both CHECK (((to_bs_year IS NULL) = (to_bs_month IS NULL))),
    CONSTRAINT ssf_additional_state_check CHECK ((state = ANY (ARRAY['active'::text, 'stopped'::text]))),
    CONSTRAINT ssf_additional_company_id_fkey FOREIGN KEY (company_id) REFERENCES public.company(id),
    CONSTRAINT ssf_additional_employee_id_fkey FOREIGN KEY (employee_id) REFERENCES public.employee(id),
    CONSTRAINT ssf_additional_request_id_fkey FOREIGN KEY (request_id) REFERENCES public.ssf_additional_request(id),
    CONSTRAINT ssf_additional_created_by_fkey FOREIGN KEY (created_by) REFERENCES public.app_user(id)
);
CREATE INDEX ssf_additional_employee_idx ON public.ssf_additional USING btree (employee_id, from_bs_year, from_bs_month);
CREATE INDEX ssf_additional_company_idx ON public.ssf_additional USING btree (company_id) WHERE (state = 'active'::text);
"""

REVERSE = """
DROP TABLE public.ssf_additional;
DROP TABLE public.ssf_additional_request;
"""

_UUID = models.Func(function='uuidv7', output_field=models.UUIDField())
_NOW = django.db.models.functions.datetime.Now()
_FK = django.db.models.deletion.DO_NOTHING


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0046_placeholder_sign_in_domain'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.CreateModel(
                    name='SsfAdditionalRequest',
                    fields=[
                        ('id', models.UUIDField(db_default=_UUID, primary_key=True, serialize=False)),
                        ('amount', models.DecimalField(decimal_places=2, max_digits=14)),
                        ('from_bs_year', models.SmallIntegerField()),
                        ('from_bs_month', models.SmallIntegerField()),
                        ('note', models.TextField(blank=True, null=True)),
                        ('status', models.TextField(choices=[('pending', 'Pending'), ('approved', 'Approved'), ('rejected', 'Rejected'), ('cancelled', 'Cancelled')], db_default='pending')),
                        ('workflow_instance_id', models.UUIDField(blank=True, null=True)),
                        ('created_at', models.DateTimeField(db_default=_NOW)),
                        ('decided_at', models.DateTimeField(blank=True, null=True)),
                        ('decision_note', models.TextField(blank=True, null=True)),
                        ('company', models.ForeignKey(on_delete=_FK, related_name='ssf_additional_requests', to='empora.company')),
                        ('employee', models.ForeignKey(on_delete=_FK, related_name='ssf_additional_requests', to='empora.employee')),
                        ('created_by', models.ForeignKey(blank=True, db_column='created_by', null=True, on_delete=_FK, related_name='ssf_additional_requests_as_created_by', to='empora.appuser')),
                        ('decided_by', models.ForeignKey(blank=True, db_column='decided_by', null=True, on_delete=_FK, related_name='ssf_additional_requests_as_decided_by', to='empora.appuser')),
                    ],
                    options={'db_table': 'ssf_additional_request'},
                ),
                migrations.CreateModel(
                    name='SsfAdditional',
                    fields=[
                        ('id', models.UUIDField(db_default=_UUID, primary_key=True, serialize=False)),
                        ('amount', models.DecimalField(decimal_places=2, max_digits=14)),
                        ('from_bs_year', models.SmallIntegerField()),
                        ('from_bs_month', models.SmallIntegerField()),
                        ('to_bs_year', models.SmallIntegerField(blank=True, null=True)),
                        ('to_bs_month', models.SmallIntegerField(blank=True, null=True)),
                        ('state', models.TextField(choices=[('active', 'Active'), ('stopped', 'Stopped')], db_default='active')),
                        ('note', models.TextField(blank=True, null=True)),
                        ('created_at', models.DateTimeField(db_default=_NOW)),
                        ('updated_at', models.DateTimeField(db_default=_NOW)),
                        ('company', models.ForeignKey(on_delete=_FK, related_name='ssf_additionals', to='empora.company')),
                        ('employee', models.ForeignKey(on_delete=_FK, related_name='ssf_additionals', to='empora.employee')),
                        ('request', models.ForeignKey(blank=True, null=True, on_delete=_FK, related_name='ssf_additionals', to='empora.ssfadditionalrequest')),
                        ('created_by', models.ForeignKey(blank=True, db_column='created_by', null=True, on_delete=_FK, related_name='ssf_additionals_as_created_by', to='empora.appuser')),
                    ],
                    options={'db_table': 'ssf_additional'},
                ),
            ],
        ),
    ]
