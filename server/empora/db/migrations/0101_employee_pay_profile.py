"""
Accounts & Tax fields of an employee as Rigo holds them (docs/rigo-parity/08-payroll-setup.md PS-13), in their own row
beside the employee: Tax paid as (single or couple), Pay through (bank deposit, cash, cheque), Fixed tax rate, Local
employee, Do not calculate tax, Do not calculate salary, Income from other sources, Gratuity number, the CIT, SSF and
PF enrolment flags (kept as Rigo shows them, even CIT "Enabled" with the scheme off), and an additional bank account
(encrypted like the first).

The yes/no flags are three-way: NULL keeps a flag Rigo never set blank, apart from an explicit No. No row means every
field is blank: pay follows the employee record as before.

No data changes.
"""
import django.db.models.deletion
import django.db.models.functions.datetime
from django.db import migrations, models

FORWARD = """
CREATE TABLE public.employee_pay_profile (
    employee_id uuid NOT NULL,
    company_id uuid NOT NULL,
    tax_status text,
    pay_through text,
    fixed_tax_rate numeric(5,2),
    local_employee boolean,
    no_tax boolean,
    no_salary boolean,
    other_income boolean,
    gratuity_no text,
    cit_enabled boolean,
    ssf_enabled boolean,
    pf_enabled boolean,
    bank2_code text,
    bank2_branch text,
    bank2_account_enc bytea,
    bank2_account_last4 text,
    updated_by uuid,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT employee_pay_profile_pkey PRIMARY KEY (employee_id),
    CONSTRAINT employee_pay_profile_tax_status_check CHECK ((tax_status = ANY (ARRAY['single'::text, 'couple'::text]))),
    CONSTRAINT employee_pay_profile_pay_through_check CHECK ((pay_through = ANY (ARRAY['bank'::text, 'cash'::text, 'cheque'::text]))),
    CONSTRAINT employee_pay_profile_fixed_tax_rate_check CHECK (((fixed_tax_rate >= (0)::numeric) AND (fixed_tax_rate <= (100)::numeric))),
    CONSTRAINT employee_pay_profile_employee_id_fkey FOREIGN KEY (employee_id) REFERENCES public.employee(id),
    CONSTRAINT employee_pay_profile_company_id_fkey FOREIGN KEY (company_id) REFERENCES public.company(id),
    CONSTRAINT employee_pay_profile_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES public.app_user(id)
);
CREATE INDEX employee_pay_profile_company_idx ON public.employee_pay_profile USING btree (company_id);
"""

REVERSE = """
DROP TABLE public.employee_pay_profile;
"""

_FK = django.db.models.deletion.DO_NOTHING


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0100_ssf_additional'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.CreateModel(
                    name='EmployeePayProfile',
                    fields=[
                        ('employee', models.OneToOneField(on_delete=_FK, primary_key=True, related_name='pay_profile', serialize=False, to='empora.employee')),
                        ('tax_status', models.TextField(blank=True, choices=[('single', 'Single'), ('couple', 'Couple')], null=True)),
                        ('pay_through', models.TextField(blank=True, choices=[('bank', 'Bank deposit'), ('cash', 'Cash'), ('cheque', 'Cheque')], null=True)),
                        ('fixed_tax_rate', models.DecimalField(blank=True, decimal_places=2, max_digits=5, null=True)),
                        ('local_employee', models.BooleanField(blank=True, null=True)),
                        ('no_tax', models.BooleanField(blank=True, null=True)),
                        ('no_salary', models.BooleanField(blank=True, null=True)),
                        ('other_income', models.BooleanField(blank=True, null=True)),
                        ('gratuity_no', models.TextField(blank=True, null=True)),
                        ('cit_enabled', models.BooleanField(blank=True, null=True)),
                        ('ssf_enabled', models.BooleanField(blank=True, null=True)),
                        ('pf_enabled', models.BooleanField(blank=True, null=True)),
                        ('bank2_code', models.TextField(blank=True, null=True)),
                        ('bank2_branch', models.TextField(blank=True, null=True)),
                        ('bank2_account_enc', models.BinaryField(blank=True, null=True)),
                        ('bank2_account_last4', models.TextField(blank=True, null=True)),
                        ('updated_at', models.DateTimeField(db_default=django.db.models.functions.datetime.Now())),
                        ('company', models.ForeignKey(on_delete=_FK, related_name='employee_pay_profiles', to='empora.company')),
                        ('updated_by', models.ForeignKey(blank=True, db_column='updated_by', null=True, on_delete=_FK, related_name='employee_pay_profiles_as_updated_by', to='empora.appuser')),
                    ],
                    options={'db_table': 'employee_pay_profile'},
                ),
            ],
        ),
    ]
