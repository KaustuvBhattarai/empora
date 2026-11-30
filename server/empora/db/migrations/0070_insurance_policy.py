"""
Insurance policy register and requests (PP-19), as Rigo's Employee Insurance and Insurance Record Request:
insurance_policy holds an employee's life, health or housing policy for a fiscal year (insurer, policy number, start,
end, payment date, annual premium, sum assured, paid by the employee or the company, the proof document, the policy it
renews). HR adds and renews them (Active); an employee's New Record or Renew is a Pending row approved through the
'insurance_policy' flow. The year's active premiums paid by the employee are the year's life and health premiums for
tax; housing counts only once a housing cap rule exists in tax.deductions.

Nothing is created for existing employees. Add-only and reversible.
"""
import django.db.models.deletion
import django.db.models.functions.datetime
from django.db import migrations, models

FORWARD = r"""
CREATE TABLE public.insurance_policy (
    id uuid DEFAULT uuidv7() NOT NULL,
    employee_id uuid NOT NULL,
    fiscal_year_start integer NOT NULL,
    kind text NOT NULL,
    insurer text NOT NULL,
    policy_no text NOT NULL,
    start_date date NOT NULL,
    end_date date NOT NULL,
    payment_date date,
    annual_premium numeric(14,2) NOT NULL,
    sum_assured numeric(16,2),
    paid_by text DEFAULT 'employee' NOT NULL,
    document_file_id uuid,
    status text DEFAULT 'active' NOT NULL,
    renewed_from_id uuid,
    reason text,
    workflow_instance_id uuid,
    decided_at timestamp with time zone,
    created_by uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT insurance_policy_pkey PRIMARY KEY (id),
    CONSTRAINT insurance_policy_kind_check CHECK ((kind = ANY (ARRAY['life'::text, 'health'::text, 'housing'::text]))),
    CONSTRAINT insurance_policy_paid_by_check CHECK ((paid_by = ANY (ARRAY['employee'::text, 'company'::text]))),
    CONSTRAINT insurance_policy_status_check CHECK ((status = ANY (ARRAY['pending'::text, 'active'::text, 'rejected'::text,
                                                                        'cancelled'::text]))),
    CONSTRAINT insurance_policy_dates_check CHECK ((end_date >= start_date)),
    CONSTRAINT insurance_policy_amounts_check CHECK (((annual_premium >= (0)::numeric) AND ((sum_assured IS NULL) OR (sum_assured >= (0)::numeric)))),
    CONSTRAINT insurance_policy_text_check CHECK (((length(btrim(insurer)) BETWEEN 1 AND 120) AND (length(btrim(policy_no)) BETWEEN 1 AND 60))),
    CONSTRAINT insurance_policy_employee_id_fkey FOREIGN KEY (employee_id) REFERENCES public.employee(id),
    CONSTRAINT insurance_policy_renewed_from_id_fkey FOREIGN KEY (renewed_from_id) REFERENCES public.insurance_policy(id),
    CONSTRAINT insurance_policy_created_by_fkey FOREIGN KEY (created_by) REFERENCES public.app_user(id)
);
CREATE INDEX insurance_policy_employee_fy_idx ON public.insurance_policy USING btree (employee_id, fiscal_year_start, kind);
CREATE UNIQUE INDEX insurance_policy_one_renewal ON public.insurance_policy USING btree (renewed_from_id)
    WHERE ((renewed_from_id IS NOT NULL) AND (status = ANY (ARRAY['pending'::text, 'active'::text])));
"""

REVERSE = r"""
DROP TABLE public.insurance_policy;
"""

NOW = django.db.models.functions.datetime.Now
FK = django.db.models.deletion.DO_NOTHING
UUID = models.Func(function='uuidv7', output_field=models.UUIDField())


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0069_cit_plan'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.CreateModel(
                    name='InsurancePolicy',
                    fields=[
                        ('id', models.UUIDField(db_default=UUID, primary_key=True, serialize=False)),
                        ('fiscal_year_start', models.IntegerField()),
                        ('kind', models.TextField(choices=[('life', 'Life'), ('health', 'Health'), ('housing', 'Housing')])),
                        ('insurer', models.TextField()),
                        ('policy_no', models.TextField()),
                        ('start_date', models.DateField()),
                        ('end_date', models.DateField()),
                        ('payment_date', models.DateField(blank=True, null=True)),
                        ('annual_premium', models.DecimalField(decimal_places=2, max_digits=14)),
                        ('sum_assured', models.DecimalField(blank=True, decimal_places=2, max_digits=16, null=True)),
                        ('paid_by', models.TextField(choices=[('employee', 'Employee'), ('company', 'Company')], db_default='employee')),
                        ('document_file_id', models.UUIDField(blank=True, null=True)),
                        ('status', models.TextField(choices=[('pending', 'Pending'), ('active', 'Active'), ('rejected', 'Rejected'),
                                                             ('cancelled', 'Cancelled')], db_default='active')),
                        ('reason', models.TextField(blank=True, null=True)),
                        ('workflow_instance_id', models.UUIDField(blank=True, null=True)),
                        ('decided_at', models.DateTimeField(blank=True, null=True)),
                        ('created_at', models.DateTimeField(db_default=NOW())),
                        ('updated_at', models.DateTimeField(db_default=NOW())),
                        ('employee', models.ForeignKey(on_delete=FK, related_name='insurance_policies', to='empora.employee')),
                        ('renewed_from', models.ForeignKey(blank=True, null=True, on_delete=FK, related_name='renewals', to='empora.insurancepolicy')),
                        ('created_by', models.ForeignKey(blank=True, db_column='created_by', null=True, on_delete=FK, related_name='+', to='empora.appuser')),
                    ],
                    options={'db_table': 'insurance_policy'},
                ),
            ],
        ),
    ]
