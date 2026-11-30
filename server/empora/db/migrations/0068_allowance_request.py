"""
Allowance types and allowance requests (PS-23), as Rigo's Allowance Types and Allowance Request:
* allowance_type: a name, a code, the earning it is paid on (Rigo's "Pay posting income head"), what a unit is (a day
  or a count, Rigo's "Units"), its Calculation (an amount per unit, or a rate of the day's wage per unit), an optional
  most units in one request, and Eligibility (levels, positions, worker categories; empty = everyone); active or
  archived.
* allowance_request: an employee's request (or HR's for them) of a type for dates and units, with a reason, approved
  through the 'allowance_request' flow; the month HR posted it to (PP-17), and the payslip and amount that paid it.

No type exists and nothing is switched on until HR adds one. Add-only and reversible.
"""
import django.contrib.postgres.fields
import django.db.models.deletion
import django.db.models.functions.datetime
from django.db import migrations, models

FORWARD = r"""
CREATE TABLE public.allowance_type (
    id uuid DEFAULT uuidv7() NOT NULL,
    company_id uuid NOT NULL,
    code text NOT NULL,
    name text NOT NULL,
    component_code text NOT NULL,
    unit text DEFAULT 'day' NOT NULL,
    calc text DEFAULT 'amount' NOT NULL,
    amount numeric(12,2),
    rate numeric(8,4),
    max_units numeric(6,2),
    eligible_levels text[] DEFAULT '{}'::text[] NOT NULL,
    eligible_designation_ids uuid[] DEFAULT '{}'::uuid[] NOT NULL,
    eligible_category_ids uuid[] DEFAULT '{}'::uuid[] NOT NULL,
    active boolean DEFAULT true NOT NULL,
    created_by uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT allowance_type_pkey PRIMARY KEY (id),
    CONSTRAINT allowance_type_company_code_key UNIQUE (company_id, code),
    CONSTRAINT allowance_type_code_check CHECK ((code ~ '^[A-Z][A-Z0-9_]{0,29}$')),
    CONSTRAINT allowance_type_name_check CHECK ((length(btrim(name)) BETWEEN 1 AND 80)),
    CONSTRAINT allowance_type_unit_check CHECK ((unit = ANY (ARRAY['day'::text, 'count'::text]))),
    CONSTRAINT allowance_type_calc_check CHECK ((((calc = 'amount'::text) AND (amount > (0)::numeric))
                                                 OR ((calc = 'rate'::text) AND (rate > (0)::numeric)))),
    CONSTRAINT allowance_type_max_check CHECK (((max_units IS NULL) OR (max_units > (0)::numeric))),
    CONSTRAINT allowance_type_company_id_fkey FOREIGN KEY (company_id) REFERENCES public.company(id),
    CONSTRAINT allowance_type_created_by_fkey FOREIGN KEY (created_by) REFERENCES public.app_user(id)
);
CREATE TABLE public.allowance_request (
    id uuid DEFAULT uuidv7() NOT NULL,
    employee_id uuid NOT NULL,
    allowance_type_id uuid NOT NULL,
    from_date date NOT NULL,
    to_date date NOT NULL,
    units numeric(6,2) NOT NULL,
    reason text NOT NULL,
    status text DEFAULT 'pending' NOT NULL,
    workflow_instance_id uuid,
    assigned boolean DEFAULT false NOT NULL,
    decided_at timestamp with time zone,
    decision_note text,
    post_bs_year smallint,
    post_bs_month smallint,
    posted_by uuid,
    posted_at timestamp with time zone,
    paid_payslip_id uuid,
    paid_amount numeric(12,2),
    created_by uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT allowance_request_pkey PRIMARY KEY (id),
    CONSTRAINT allowance_request_dates_check CHECK ((to_date >= from_date)),
    CONSTRAINT allowance_request_units_check CHECK ((units > (0)::numeric)),
    CONSTRAINT allowance_request_status_check CHECK ((status = ANY (ARRAY['pending'::text, 'approved'::text, 'rejected'::text,
                                                                         'cancelled'::text, 'posted'::text, 'paid'::text]))),
    CONSTRAINT allowance_request_post_check CHECK (((post_bs_year IS NULL) = (post_bs_month IS NULL))
                                                   AND ((post_bs_month IS NULL) OR (post_bs_month BETWEEN 1 AND 12))),
    CONSTRAINT allowance_request_employee_id_fkey FOREIGN KEY (employee_id) REFERENCES public.employee(id),
    CONSTRAINT allowance_request_type_id_fkey FOREIGN KEY (allowance_type_id) REFERENCES public.allowance_type(id),
    CONSTRAINT allowance_request_paid_payslip_id_fkey FOREIGN KEY (paid_payslip_id) REFERENCES public.payslip(id),
    CONSTRAINT allowance_request_posted_by_fkey FOREIGN KEY (posted_by) REFERENCES public.app_user(id),
    CONSTRAINT allowance_request_created_by_fkey FOREIGN KEY (created_by) REFERENCES public.app_user(id)
);
CREATE INDEX allowance_request_employee_idx ON public.allowance_request USING btree (employee_id, status);
CREATE INDEX allowance_request_type_idx ON public.allowance_request USING btree (allowance_type_id);
"""

REVERSE = r"""
DROP TABLE public.allowance_request;
DROP TABLE public.allowance_type;
"""

NOW = django.db.models.functions.datetime.Now
FK = django.db.models.deletion.DO_NOTHING
Array = django.contrib.postgres.fields.ArrayField
UUID = models.Func(function='uuidv7', output_field=models.UUIDField())


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0067_ot_type_rules'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.CreateModel(
                    name='AllowanceType',
                    fields=[
                        ('id', models.UUIDField(db_default=UUID, primary_key=True, serialize=False)),
                        ('code', models.TextField()),
                        ('name', models.TextField()),
                        ('component_code', models.TextField()),
                        ('unit', models.TextField(choices=[('day', 'Days'), ('count', 'Units')], db_default='day')),
                        ('calc', models.TextField(choices=[('amount', 'Amount per unit'), ('rate', "Rate of the day's wage per unit")],
                                                  db_default='amount')),
                        ('amount', models.DecimalField(blank=True, decimal_places=2, max_digits=12, null=True)),
                        ('rate', models.DecimalField(blank=True, decimal_places=4, max_digits=8, null=True)),
                        ('max_units', models.DecimalField(blank=True, decimal_places=2, max_digits=6, null=True)),
                        ('eligible_levels', Array(base_field=models.TextField(), db_default=[], size=None)),
                        ('eligible_designation_ids', Array(base_field=models.UUIDField(), db_default=[], size=None)),
                        ('eligible_category_ids', Array(base_field=models.UUIDField(), db_default=[], size=None)),
                        ('active', models.BooleanField(db_default=True)),
                        ('created_at', models.DateTimeField(db_default=NOW())),
                        ('updated_at', models.DateTimeField(db_default=NOW())),
                        ('company', models.ForeignKey(on_delete=FK, related_name='allowance_types', to='empora.company')),
                        ('created_by', models.ForeignKey(blank=True, db_column='created_by', null=True, on_delete=FK, related_name='+', to='empora.appuser')),
                    ],
                    options={'db_table': 'allowance_type', 'unique_together': {('company', 'code')}},
                ),
                migrations.CreateModel(
                    name='AllowanceRequest',
                    fields=[
                        ('id', models.UUIDField(db_default=UUID, primary_key=True, serialize=False)),
                        ('from_date', models.DateField()),
                        ('to_date', models.DateField()),
                        ('units', models.DecimalField(decimal_places=2, max_digits=6)),
                        ('reason', models.TextField()),
                        ('status', models.TextField(choices=[('pending', 'Pending'), ('approved', 'Approved'), ('rejected', 'Rejected'),
                                                             ('cancelled', 'Cancelled'), ('posted', 'Posted'), ('paid', 'Paid')], db_default='pending')),
                        ('workflow_instance_id', models.UUIDField(blank=True, null=True)),
                        ('assigned', models.BooleanField(db_default=False)),
                        ('decided_at', models.DateTimeField(blank=True, null=True)),
                        ('decision_note', models.TextField(blank=True, null=True)),
                        ('post_bs_year', models.SmallIntegerField(blank=True, null=True)),
                        ('post_bs_month', models.SmallIntegerField(blank=True, null=True)),
                        ('posted_at', models.DateTimeField(blank=True, null=True)),
                        ('paid_amount', models.DecimalField(blank=True, decimal_places=2, max_digits=12, null=True)),
                        ('created_at', models.DateTimeField(db_default=NOW())),
                        ('updated_at', models.DateTimeField(db_default=NOW())),
                        ('employee', models.ForeignKey(on_delete=FK, related_name='allowance_requests', to='empora.employee')),
                        ('allowance_type', models.ForeignKey(on_delete=FK, related_name='requests', to='empora.allowancetype')),
                        ('paid_payslip', models.ForeignKey(blank=True, null=True, on_delete=FK, related_name='+', to='empora.payslip')),
                        ('posted_by', models.ForeignKey(blank=True, db_column='posted_by', null=True, on_delete=FK, related_name='+', to='empora.appuser')),
                        ('created_by', models.ForeignKey(blank=True, db_column='created_by', null=True, on_delete=FK, related_name='+', to='empora.appuser')),
                    ],
                    options={'db_table': 'allowance_request'},
                ),
            ],
        ),
    ]
