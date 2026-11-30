"""
Loan and advance schemes (docs/rigo-parity/08-payroll-setup.md PS-10), as Rigo's loan and advance deduction heads.

* loan_scheme: a company's loan or advance heads. Each is recovered on its own payslip line, the salary component
  (a deduction) of the same code. Kind is Rigo's calculation method: Advance, Loan Repayment or General Advance.
* loan gains its scheme (null for a loan recorded before schemes: it stays on the shared LOAN line), the date it was
  taken on, how it is repaid (a fixed monthly amount, or month-wise amounts in loan_schedule), what was recovered
  before Empora (the opening balance loaded from Rigo) and Rigo's free-text "Loan account".
* loan_schedule: the months and amounts of a month-wise plan.
* No company's data is written here. A company gets Rigo's three heads at HKU (Salary Advance Deduction SALA,
  Own Your Vehicle Scheme OYVS, Advance ADVAN, each with its deduction component) when it is created
  (payroll/seeds.py), or, for a company that has no head yet, the first time loans or advances are opened
  (payroll/loans.py ensure_loan_defaults, audited).

Add-only: existing loans keep no scheme and are recovered as before. Reversible.
"""
import django.db.models.deletion
import django.db.models.functions.datetime
from django.db import migrations, models

FORWARD = """
CREATE TABLE public.loan_scheme (
    id uuid DEFAULT uuidv7() NOT NULL,
    company_id uuid NOT NULL,
    code text NOT NULL,
    name text NOT NULL,
    kind text NOT NULL,
    active boolean DEFAULT true NOT NULL,
    sort_order integer DEFAULT 0 NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT loan_scheme_pkey PRIMARY KEY (id),
    CONSTRAINT loan_scheme_company_code_key UNIQUE (company_id, code),
    CONSTRAINT loan_scheme_kind_check CHECK ((kind = ANY (ARRAY['advance'::text, 'loan'::text, 'general_advance'::text]))),
    CONSTRAINT loan_scheme_code_check CHECK ((code ~ '^[A-Z][A-Z0-9_]{1,30}$'::text)),
    CONSTRAINT loan_scheme_name_check CHECK ((length(btrim(name)) >= 1)),
    CONSTRAINT loan_scheme_company_id_fkey FOREIGN KEY (company_id) REFERENCES public.company(id),
    CONSTRAINT loan_scheme_component_fkey FOREIGN KEY (company_id, code) REFERENCES public.salary_component(company_id, code)
);

ALTER TABLE public.loan
    ADD COLUMN scheme_id uuid,
    ADD COLUMN taken_on date,
    ADD COLUMN schedule_mode text DEFAULT 'fixed'::text NOT NULL,
    ADD COLUMN opening_repaid numeric(14,2) DEFAULT 0 NOT NULL,
    ADD COLUMN account_ref text;
ALTER TABLE public.loan
    ADD CONSTRAINT loan_scheme_id_fkey FOREIGN KEY (scheme_id) REFERENCES public.loan_scheme(id),
    ADD CONSTRAINT loan_schedule_mode_check CHECK ((schedule_mode = ANY (ARRAY['fixed'::text, 'month_wise'::text]))),
    ADD CONSTRAINT loan_opening_repaid_check CHECK (((opening_repaid >= (0)::numeric) AND (opening_repaid <= principal)));
CREATE INDEX loan_scheme_idx ON public.loan USING btree (scheme_id) WHERE (scheme_id IS NOT NULL);

CREATE TABLE public.loan_schedule (
    id uuid DEFAULT uuidv7() NOT NULL,
    loan_id uuid NOT NULL,
    bs_year smallint NOT NULL,
    bs_month smallint NOT NULL,
    amount numeric(14,2) NOT NULL,
    CONSTRAINT loan_schedule_pkey PRIMARY KEY (id),
    CONSTRAINT loan_schedule_month_key UNIQUE (loan_id, bs_year, bs_month),
    CONSTRAINT loan_schedule_month_check CHECK (((bs_month >= 1) AND (bs_month <= 12))),
    CONSTRAINT loan_schedule_amount_check CHECK ((amount >= (0)::numeric)),
    CONSTRAINT loan_schedule_loan_id_fkey FOREIGN KEY (loan_id) REFERENCES public.loan(id) ON DELETE CASCADE
);
"""

REVERSE = """
DROP TABLE public.loan_schedule;
ALTER TABLE public.loan DROP CONSTRAINT loan_opening_repaid_check, DROP CONSTRAINT loan_schedule_mode_check,
    DROP CONSTRAINT loan_scheme_id_fkey;
DROP INDEX public.loan_scheme_idx;
ALTER TABLE public.loan DROP COLUMN account_ref, DROP COLUMN opening_repaid, DROP COLUMN schedule_mode, DROP COLUMN taken_on,
    DROP COLUMN scheme_id;
DROP TABLE public.loan_scheme;
"""


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0046_placeholder_sign_in_domain'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.CreateModel(
                    name='LoanScheme',
                    fields=[
                        ('id', models.UUIDField(db_default=models.Func(function='uuidv7', output_field=models.UUIDField()), primary_key=True, serialize=False)),
                        ('code', models.TextField()),
                        ('name', models.TextField()),
                        ('kind', models.TextField(choices=[('advance', 'Advance'), ('loan', 'Loan Repayment'), ('general_advance', 'General Advance')])),
                        ('active', models.BooleanField(db_default=True)),
                        ('sort_order', models.IntegerField(db_default=0)),
                        ('created_at', models.DateTimeField(db_default=django.db.models.functions.datetime.Now())),
                        ('company', models.ForeignKey(on_delete=django.db.models.deletion.DO_NOTHING, related_name='loan_schemes', to='empora.company')),
                    ],
                    options={
                        'db_table': 'loan_scheme',
                        'unique_together': {('company', 'code')},
                    },
                ),
                migrations.AddField(
                    model_name='loan',
                    name='scheme',
                    field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.DO_NOTHING, related_name='loans', to='empora.loanscheme'),
                ),
                migrations.AddField(
                    model_name='loan',
                    name='taken_on',
                    field=models.DateField(blank=True, null=True),
                ),
                migrations.AddField(
                    model_name='loan',
                    name='schedule_mode',
                    field=models.TextField(choices=[('fixed', 'Fixed monthly amount'), ('month_wise', 'Month-wise amount')], db_default='fixed'),
                ),
                migrations.AddField(
                    model_name='loan',
                    name='opening_repaid',
                    field=models.DecimalField(db_default=0, decimal_places=2, max_digits=14),
                ),
                migrations.AddField(
                    model_name='loan',
                    name='account_ref',
                    field=models.TextField(blank=True, null=True),
                ),
                migrations.CreateModel(
                    name='LoanSchedule',
                    fields=[
                        ('id', models.UUIDField(db_default=models.Func(function='uuidv7', output_field=models.UUIDField()), primary_key=True, serialize=False)),
                        ('bs_year', models.SmallIntegerField()),
                        ('bs_month', models.SmallIntegerField()),
                        ('amount', models.DecimalField(decimal_places=2, max_digits=14)),
                        ('loan', models.ForeignKey(on_delete=django.db.models.deletion.DO_NOTHING, related_name='schedule', to='empora.loan')),
                    ],
                    options={
                        'db_table': 'loan_schedule',
                        'unique_together': {('loan', 'bs_year', 'bs_month')},
                    },
                ),
            ],
        ),
    ]
