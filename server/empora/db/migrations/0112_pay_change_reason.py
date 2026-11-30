"""
Per-head pay on the employee record (docs/rigo-parity/08-payroll-setup.md PS-8), as Rigo's Pay & Benefits.

* pay_change_reason: a company's event reasons for a pay change, seeded for every company with Rigo's 15 at HKU, in
  Rigo's order: Confirmation, Renewal, Promotion, Other, Re-Appointment, Salary Revised, Remanaged, Contract renewal,
  Appointment, Transfer, Assignment, Annual Increment, Increment, Inter Dept Transfer, Extension.
* salary_assignment (and its append-only history) gains the reason and note of the change that put it in force, and
  the heads disabled from its start (a disabled head is paid nothing from then on and is listed as Disabled).
* salary_assignment_line: a head given to one person outside their salary structure (Rigo's Assign Income and
  Assign Deduction), with its amount (none until it is set) from a BS month, and optionally until one (a deduction
  that stops after a month needs no new assignment).

Add-only and reversible.
"""
import django.contrib.postgres.fields
import django.db.models.deletion
import django.db.models.functions.datetime
from django.db import migrations, models

REASONS = ("(VALUES ('CONFIRMATION', 'Confirmation', 1), ('RENEWAL', 'Renewal', 2), ('PROMOTION', 'Promotion', 3), "
           "('OTHER', 'Other', 4), ('RE_APPOINTMENT', 'Re-Appointment', 5), ('SALARY_REVISED', 'Salary Revised', 6), "
           "('REMANAGED', 'Remanaged', 7), ('CONTRACT_RENEWAL', 'Contract renewal', 8), ('APPOINTMENT', 'Appointment', 9), "
           "('TRANSFER', 'Transfer', 10), ('ASSIGNMENT', 'Assignment', 11), ('ANNUAL_INCREMENT', 'Annual Increment', 12), "
           "('INCREMENT', 'Increment', 13), ('INTER_DEPT_TRANSFER', 'Inter Dept Transfer', 14), ('EXTENSION', 'Extension', 15)) "
           "AS r(code, name, sort)")

FORWARD = f"""
CREATE TABLE public.pay_change_reason (
    id uuid DEFAULT uuidv7() NOT NULL,
    company_id uuid NOT NULL,
    code text NOT NULL,
    name text NOT NULL,
    sort_order integer DEFAULT 0 NOT NULL,
    active boolean DEFAULT true NOT NULL,
    CONSTRAINT pay_change_reason_pkey PRIMARY KEY (id),
    CONSTRAINT pay_change_reason_company_code_key UNIQUE (company_id, code),
    CONSTRAINT pay_change_reason_code_check CHECK ((code ~ '^[A-Z][A-Z0-9_]{{1,40}}$'::text)),
    CONSTRAINT pay_change_reason_name_check CHECK ((length(btrim(name)) >= 1)),
    CONSTRAINT pay_change_reason_company_id_fkey FOREIGN KEY (company_id) REFERENCES public.company(id)
);

ALTER TABLE public.salary_assignment
    ADD COLUMN reason_code text,
    ADD COLUMN note text,
    ADD COLUMN disabled_codes text[] DEFAULT '{{}}'::text[] NOT NULL;
ALTER TABLE public.salary_assignment_history
    ADD COLUMN reason_code text,
    ADD COLUMN note text,
    ADD COLUMN disabled_codes text[] DEFAULT '{{}}'::text[] NOT NULL;

CREATE TABLE public.salary_assignment_line (
    id uuid DEFAULT uuidv7() NOT NULL,
    employee_id uuid NOT NULL,
    code text NOT NULL,
    amount numeric(14,2),
    from_bs_year smallint NOT NULL,
    from_bs_month smallint NOT NULL,
    to_bs_year smallint,
    to_bs_month smallint,
    reason_code text,
    note text,
    created_by uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT salary_assignment_line_pkey PRIMARY KEY (id),
    CONSTRAINT salary_assignment_line_from_check CHECK (((from_bs_month >= 1) AND (from_bs_month <= 12))),
    CONSTRAINT salary_assignment_line_to_check CHECK ((((to_bs_year IS NULL) = (to_bs_month IS NULL))
        AND ((to_bs_month IS NULL) OR ((to_bs_month >= 1) AND (to_bs_month <= 12)))
        AND ((to_bs_year IS NULL) OR (ROW(to_bs_year, to_bs_month) >= ROW(from_bs_year, from_bs_month))))),
    CONSTRAINT salary_assignment_line_amount_check CHECK (((amount IS NULL) OR (amount >= (0)::numeric))),
    CONSTRAINT salary_assignment_line_employee_id_fkey FOREIGN KEY (employee_id) REFERENCES public.employee(id),
    CONSTRAINT salary_assignment_line_created_by_fkey FOREIGN KEY (created_by) REFERENCES public.app_user(id)
);
CREATE INDEX salary_assignment_line_employee_idx ON public.salary_assignment_line USING btree (employee_id, code);

INSERT INTO public.pay_change_reason (company_id, code, name, sort_order)
SELECT c.id, r.code, r.name, r.sort FROM public.company c CROSS JOIN {REASONS}
ON CONFLICT (company_id, code) DO NOTHING;
"""

REVERSE = """
DROP TABLE public.salary_assignment_line;
ALTER TABLE public.salary_assignment_history DROP COLUMN disabled_codes, DROP COLUMN note, DROP COLUMN reason_code;
ALTER TABLE public.salary_assignment DROP COLUMN disabled_codes, DROP COLUMN note, DROP COLUMN reason_code;
DROP TABLE public.pay_change_reason;
"""


def _changed(model):
    return [
        migrations.AddField(model_name=model, name='reason_code', field=models.TextField(blank=True, null=True)),
        migrations.AddField(model_name=model, name='note', field=models.TextField(blank=True, null=True)),
        migrations.AddField(model_name=model, name='disabled_codes',
                            field=django.contrib.postgres.fields.ArrayField(base_field=models.TextField(), db_default=[], size=None)),
    ]


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0111_payroll_voucher'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.CreateModel(
                    name='PayChangeReason',
                    fields=[
                        ('id', models.UUIDField(db_default=models.Func(function='uuidv7', output_field=models.UUIDField()), primary_key=True, serialize=False)),
                        ('code', models.TextField()),
                        ('name', models.TextField()),
                        ('sort_order', models.IntegerField(db_default=0)),
                        ('active', models.BooleanField(db_default=True)),
                        ('company', models.ForeignKey(on_delete=django.db.models.deletion.DO_NOTHING, related_name='pay_change_reasons', to='empora.company')),
                    ],
                    options={
                        'db_table': 'pay_change_reason',
                        'unique_together': {('company', 'code')},
                    },
                ),
                *_changed('salaryassignment'),
                *_changed('salaryassignmenthistory'),
                migrations.CreateModel(
                    name='SalaryAssignmentLine',
                    fields=[
                        ('id', models.UUIDField(db_default=models.Func(function='uuidv7', output_field=models.UUIDField()), primary_key=True, serialize=False)),
                        ('code', models.TextField()),
                        ('amount', models.DecimalField(blank=True, decimal_places=2, max_digits=14, null=True)),
                        ('from_bs_year', models.SmallIntegerField()),
                        ('from_bs_month', models.SmallIntegerField()),
                        ('to_bs_year', models.SmallIntegerField(blank=True, null=True)),
                        ('to_bs_month', models.SmallIntegerField(blank=True, null=True)),
                        ('reason_code', models.TextField(blank=True, null=True)),
                        ('note', models.TextField(blank=True, null=True)),
                        ('created_at', models.DateTimeField(db_default=django.db.models.functions.datetime.Now())),
                        ('created_by', models.ForeignKey(blank=True, db_column='created_by', null=True, on_delete=django.db.models.deletion.DO_NOTHING, related_name='+', to='empora.appuser')),
                        ('employee', models.ForeignKey(on_delete=django.db.models.deletion.DO_NOTHING, related_name='pay_lines', to='empora.employee')),
                    ],
                    options={
                        'db_table': 'salary_assignment_line',
                    },
                ),
            ],
        ),
    ]
