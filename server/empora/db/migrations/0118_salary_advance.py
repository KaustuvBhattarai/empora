"""
Salary advance rule and employee advance request (docs/rigo-parity/08-payroll-setup.md PS-19), as Rigo's Salary Advance
Rule and Advance Requests.

salary_advance_rule: one per company. The advance head it is recovered on (a loan scheme), the most repayment months,
how many months the start may be put off, the eligible salary heads (the base of the % limit), where service is counted
from, whether employees may request, and per worker category (Rigo's Status) the minimum service months and the most
% of the eligible salary.

advance_request: an employee's request through the approvals inbox; approval creates the loan (loan_id).
"""
import django.contrib.postgres.fields
import django.db.models.deletion
import django.db.models.functions.datetime
from django.db import migrations, models

FORWARD = """
CREATE TABLE public.salary_advance_rule (
    id uuid DEFAULT uuidv7() NOT NULL PRIMARY KEY,
    company_id uuid NOT NULL REFERENCES public.company(id),
    scheme_id uuid REFERENCES public.loan_scheme(id),
    max_installments smallint DEFAULT 6 NOT NULL,
    max_start_deferral smallint DEFAULT 2 NOT NULL,
    base_codes text[] DEFAULT '{}'::text[] NOT NULL,
    service_from text DEFAULT 'join' NOT NULL,
    requests_enabled boolean DEFAULT true NOT NULL,
    categories jsonb DEFAULT '[]'::jsonb NOT NULL,
    updated_by uuid REFERENCES public.app_user(id),
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT salary_advance_rule_company_key UNIQUE (company_id),
    CONSTRAINT salary_advance_rule_installments_check CHECK (((max_installments >= 1) AND (max_installments <= 120))),
    CONSTRAINT salary_advance_rule_deferral_check CHECK (((max_start_deferral >= 0) AND (max_start_deferral <= 12))),
    CONSTRAINT salary_advance_rule_service_from_check CHECK ((service_from = ANY (ARRAY['join'::text, 'status'::text])))
);

CREATE TABLE public.advance_request (
    id uuid DEFAULT uuidv7() NOT NULL PRIMARY KEY,
    company_id uuid NOT NULL REFERENCES public.company(id),
    employee_id uuid NOT NULL REFERENCES public.employee(id),
    scheme_id uuid NOT NULL REFERENCES public.loan_scheme(id),
    amount numeric(14,2) NOT NULL,
    installments smallint NOT NULL,
    start_bs_year smallint NOT NULL,
    start_bs_month smallint NOT NULL,
    reason text NOT NULL,
    max_allowed numeric(14,2) NOT NULL,
    status text DEFAULT 'pending' NOT NULL,
    workflow_instance_id uuid REFERENCES public.workflow_instance(id),
    loan_id uuid REFERENCES public.loan(id),
    created_by uuid REFERENCES public.app_user(id),
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    decided_by uuid REFERENCES public.app_user(id),
    decided_at timestamp with time zone,
    decision_reason text,
    CONSTRAINT advance_request_amount_check CHECK ((amount > (0)::numeric)),
    CONSTRAINT advance_request_installments_check CHECK ((installments >= 1)),
    CONSTRAINT advance_request_month_check CHECK (((start_bs_month >= 1) AND (start_bs_month <= 12))),
    CONSTRAINT advance_request_status_check CHECK ((status = ANY (ARRAY['pending'::text, 'approved'::text, 'rejected'::text,
                                                                        'cancelled'::text])))
);
CREATE INDEX advance_request_company_idx ON public.advance_request USING btree (company_id, status, created_at DESC);
CREATE INDEX advance_request_employee_idx ON public.advance_request USING btree (employee_id, created_at DESC);
"""

REVERSE = """
DROP TABLE public.advance_request;
DROP TABLE public.salary_advance_rule;
"""


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0117_hold_month'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.CreateModel(
                    name='SalaryAdvanceRule',
                    fields=[
                        ('id', models.UUIDField(db_default=models.Func(function='uuidv7', output_field=models.UUIDField()), primary_key=True, serialize=False)),
                        ('max_installments', models.SmallIntegerField(db_default=6)),
                        ('max_start_deferral', models.SmallIntegerField(db_default=2)),
                        ('base_codes', django.contrib.postgres.fields.ArrayField(base_field=models.TextField(), db_default=[], size=None)),
                        ('service_from', models.TextField(choices=[('join', 'Date of Joining'), ('status', 'Eligible Status change date')],
                                                          db_default='join')),
                        ('requests_enabled', models.BooleanField(db_default=True)),
                        ('categories', models.JSONField(db_default=[])),
                        ('updated_at', models.DateTimeField(db_default=django.db.models.functions.datetime.Now())),
                        ('company', models.OneToOneField(on_delete=django.db.models.deletion.DO_NOTHING, related_name='+', to='empora.company')),
                        ('scheme', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.DO_NOTHING, related_name='+', to='empora.loanscheme')),
                        ('updated_by', models.ForeignKey(blank=True, db_column='updated_by', null=True, on_delete=django.db.models.deletion.DO_NOTHING, related_name='+',
                                                         to='empora.appuser')),
                    ],
                    options={'db_table': 'salary_advance_rule'},
                ),
                migrations.CreateModel(
                    name='AdvanceRequest',
                    fields=[
                        ('id', models.UUIDField(db_default=models.Func(function='uuidv7', output_field=models.UUIDField()), primary_key=True, serialize=False)),
                        ('amount', models.DecimalField(decimal_places=2, max_digits=14)),
                        ('installments', models.SmallIntegerField()),
                        ('start_bs_year', models.SmallIntegerField()),
                        ('start_bs_month', models.SmallIntegerField()),
                        ('reason', models.TextField()),
                        ('max_allowed', models.DecimalField(decimal_places=2, max_digits=14)),
                        ('status', models.TextField(choices=[('pending', 'Pending'), ('approved', 'Approved'), ('rejected', 'Rejected'),
                                                             ('cancelled', 'Cancelled')], db_default='pending')),
                        ('created_at', models.DateTimeField(db_default=django.db.models.functions.datetime.Now())),
                        ('decided_at', models.DateTimeField(blank=True, null=True)),
                        ('decision_reason', models.TextField(blank=True, null=True)),
                        ('company', models.ForeignKey(on_delete=django.db.models.deletion.DO_NOTHING, related_name='+', to='empora.company')),
                        ('employee', models.ForeignKey(on_delete=django.db.models.deletion.DO_NOTHING, related_name='+', to='empora.employee')),
                        ('scheme', models.ForeignKey(on_delete=django.db.models.deletion.DO_NOTHING, related_name='+', to='empora.loanscheme')),
                        ('workflow_instance', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.DO_NOTHING, related_name='+',
                                                                to='empora.workflowinstance')),
                        ('loan', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.DO_NOTHING, related_name='+', to='empora.loan')),
                        ('created_by', models.ForeignKey(blank=True, db_column='created_by', null=True, on_delete=django.db.models.deletion.DO_NOTHING, related_name='+',
                                                         to='empora.appuser')),
                        ('decided_by', models.ForeignKey(blank=True, db_column='decided_by', null=True, on_delete=django.db.models.deletion.DO_NOTHING, related_name='+',
                                                         to='empora.appuser')),
                    ],
                    options={'db_table': 'advance_request'},
                ),
            ],
        ),
    ]
