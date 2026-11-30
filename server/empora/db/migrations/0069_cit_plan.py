"""
CIT plans and CIT requests (PP-18), as Rigo's Monthly CIT Table and CIT Request:
* cit_plan: one per employee and fiscal year: the method (Fixed, Percent or Optimum), the amount or the rate of the
  chosen heads, auto provision, external CIT (paid outside payroll; it counts toward the retirement deduction and is
  never deducted from pay), the CIT account number (encrypted), and the 12 monthly amounts (Shrawan first). A run
  deducts its month's amount; with no plan, the verified tax declaration's CIT applies as before.
* cit_change_request: an employee's request to change their CIT from a month of the year, approved through the
  'cit_change' flow; approval changes the plan from that month, earlier months stay as they were.

Nothing is created for existing employees. Add-only and reversible.
"""
import django.contrib.postgres.fields
import django.db.models.deletion
import django.db.models.functions.datetime
from django.db import migrations, models

FORWARD = r"""
CREATE TABLE public.cit_plan (
    id uuid DEFAULT uuidv7() NOT NULL,
    employee_id uuid NOT NULL,
    fiscal_year_start integer NOT NULL,
    method text DEFAULT 'fixed' NOT NULL,
    amount numeric(14,2),
    rate numeric(6,4),
    base_codes text[] DEFAULT '{}'::text[] NOT NULL,
    auto_provision boolean DEFAULT false NOT NULL,
    external_annual numeric(14,2) DEFAULT 0 NOT NULL,
    account_no_enc bytea,
    months jsonb DEFAULT '[]'::jsonb NOT NULL,
    note text,
    updated_by uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT cit_plan_pkey PRIMARY KEY (id),
    CONSTRAINT cit_plan_employee_fy_key UNIQUE (employee_id, fiscal_year_start),
    CONSTRAINT cit_plan_method_check CHECK ((method = ANY (ARRAY['fixed'::text, 'percent'::text, 'optimum'::text]))),
    CONSTRAINT cit_plan_rate_check CHECK (((method <> 'percent'::text) OR ((rate > (0)::numeric) AND (rate <= (1)::numeric)
                                          AND (cardinality(base_codes) > 0)))),
    CONSTRAINT cit_plan_amounts_check CHECK (((amount IS NULL) OR (amount >= (0)::numeric)) AND (external_annual >= (0)::numeric)),
    CONSTRAINT cit_plan_months_check CHECK (((jsonb_typeof(months) = 'array'::text) AND (jsonb_array_length(months) = ANY (ARRAY[0, 12])))),
    CONSTRAINT cit_plan_employee_id_fkey FOREIGN KEY (employee_id) REFERENCES public.employee(id),
    CONSTRAINT cit_plan_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES public.app_user(id)
);
CREATE TABLE public.cit_change_request (
    id uuid DEFAULT uuidv7() NOT NULL,
    employee_id uuid NOT NULL,
    fiscal_year_start integer NOT NULL,
    method text DEFAULT 'fixed' NOT NULL,
    amount numeric(14,2),
    rate numeric(6,4),
    from_month smallint NOT NULL,
    external_annual numeric(14,2),
    reason text NOT NULL,
    status text DEFAULT 'pending' NOT NULL,
    workflow_instance_id uuid,
    decided_at timestamp with time zone,
    created_by uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT cit_change_request_pkey PRIMARY KEY (id),
    CONSTRAINT cit_change_request_method_check CHECK ((method = ANY (ARRAY['fixed'::text, 'percent'::text]))),
    CONSTRAINT cit_change_request_value_check CHECK ((((method = 'fixed'::text) AND (amount >= (0)::numeric))
                                                     OR ((method = 'percent'::text) AND (rate > (0)::numeric) AND (rate <= (1)::numeric)))),
    CONSTRAINT cit_change_request_month_check CHECK (((from_month >= 1) AND (from_month <= 12))),
    CONSTRAINT cit_change_request_status_check CHECK ((status = ANY (ARRAY['pending'::text, 'approved'::text, 'rejected'::text,
                                                                          'cancelled'::text]))),
    CONSTRAINT cit_change_request_employee_id_fkey FOREIGN KEY (employee_id) REFERENCES public.employee(id),
    CONSTRAINT cit_change_request_created_by_fkey FOREIGN KEY (created_by) REFERENCES public.app_user(id)
);
CREATE INDEX cit_change_request_employee_idx ON public.cit_change_request USING btree (employee_id, status);
"""

REVERSE = r"""
DROP TABLE public.cit_change_request;
DROP TABLE public.cit_plan;
"""

NOW = django.db.models.functions.datetime.Now
FK = django.db.models.deletion.DO_NOTHING
UUID = models.Func(function='uuidv7', output_field=models.UUIDField())


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0068_allowance_request'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.CreateModel(
                    name='CitPlan',
                    fields=[
                        ('id', models.UUIDField(db_default=UUID, primary_key=True, serialize=False)),
                        ('fiscal_year_start', models.IntegerField()),
                        ('method', models.TextField(choices=[('fixed', 'Fixed'), ('percent', 'Percent'), ('optimum', 'Optimum')],
                                                    db_default='fixed')),
                        ('amount', models.DecimalField(blank=True, decimal_places=2, max_digits=14, null=True)),
                        ('rate', models.DecimalField(blank=True, decimal_places=4, max_digits=6, null=True)),
                        ('base_codes', django.contrib.postgres.fields.ArrayField(base_field=models.TextField(), db_default=[], size=None)),
                        ('auto_provision', models.BooleanField(db_default=False)),
                        ('external_annual', models.DecimalField(db_default=0, decimal_places=2, max_digits=14)),
                        ('account_no_enc', models.BinaryField(blank=True, null=True)),
                        ('months', models.JSONField(db_default=[])),
                        ('note', models.TextField(blank=True, null=True)),
                        ('created_at', models.DateTimeField(db_default=NOW())),
                        ('updated_at', models.DateTimeField(db_default=NOW())),
                        ('employee', models.ForeignKey(on_delete=FK, related_name='cit_plans', to='empora.employee')),
                        ('updated_by', models.ForeignKey(blank=True, db_column='updated_by', null=True, on_delete=FK, related_name='+', to='empora.appuser')),
                    ],
                    options={'db_table': 'cit_plan', 'unique_together': {('employee', 'fiscal_year_start')}},
                ),
                migrations.CreateModel(
                    name='CitChangeRequest',
                    fields=[
                        ('id', models.UUIDField(db_default=UUID, primary_key=True, serialize=False)),
                        ('fiscal_year_start', models.IntegerField()),
                        ('method', models.TextField(choices=[('fixed', 'Fixed'), ('percent', 'Percent')], db_default='fixed')),
                        ('amount', models.DecimalField(blank=True, decimal_places=2, max_digits=14, null=True)),
                        ('rate', models.DecimalField(blank=True, decimal_places=4, max_digits=6, null=True)),
                        ('from_month', models.SmallIntegerField()),
                        ('external_annual', models.DecimalField(blank=True, decimal_places=2, max_digits=14, null=True)),
                        ('reason', models.TextField()),
                        ('status', models.TextField(choices=[('pending', 'Pending'), ('approved', 'Approved'), ('rejected', 'Rejected'),
                                                             ('cancelled', 'Cancelled')], db_default='pending')),
                        ('workflow_instance_id', models.UUIDField(blank=True, null=True)),
                        ('decided_at', models.DateTimeField(blank=True, null=True)),
                        ('created_at', models.DateTimeField(db_default=NOW())),
                        ('updated_at', models.DateTimeField(db_default=NOW())),
                        ('employee', models.ForeignKey(on_delete=FK, related_name='cit_change_requests', to='empora.employee')),
                        ('created_by', models.ForeignKey(blank=True, db_column='created_by', null=True, on_delete=FK, related_name='+', to='empora.appuser')),
                    ],
                    options={'db_table': 'cit_change_request'},
                ),
            ],
        ),
    ]
