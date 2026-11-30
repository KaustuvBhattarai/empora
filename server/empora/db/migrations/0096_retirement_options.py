"""
Retirement fund options (PS-17), as Rigo's Retirement Fund and PF Deduction Options have them:
- employee.ssf_pay_to_employee: the SSF contributions are paid to the employee as taxable pay, not deducted or deposited;
- employee.pf_method ('default', 'fixed', 'percent'), pf_value and pf_base_codes: a provident fund deduction of a fixed
  amount or a percentage of chosen heads, which can run beside the SSF;
- salary_component.retirement_fund: a deduction head that counts toward the retirement deduction (an other fund);
- tax_declaration.external_cit: CIT paid outside payroll in the year, counted toward the retirement deduction.
Defaults leave every company's numbers as they are.
"""
from django.contrib.postgres.fields import ArrayField
from django.db import migrations, models

FORWARD = r"""
ALTER TABLE public.employee
    ADD COLUMN ssf_pay_to_employee boolean NOT NULL DEFAULT false,
    ADD COLUMN pf_method text NOT NULL DEFAULT 'default' CHECK (pf_method IN ('default', 'fixed', 'percent')),
    ADD COLUMN pf_value numeric(12,4) CHECK (pf_value IS NULL OR pf_value > 0),
    ADD COLUMN pf_base_codes text[] NOT NULL DEFAULT ARRAY['BASIC']::text[];
ALTER TABLE public.salary_component ADD COLUMN retirement_fund boolean NOT NULL DEFAULT false;
ALTER TABLE public.tax_declaration ADD COLUMN external_cit numeric(12,2) NOT NULL DEFAULT 0 CHECK (external_cit >= 0);
"""

REVERSE = r"""
ALTER TABLE public.tax_declaration DROP COLUMN external_cit;
ALTER TABLE public.salary_component DROP COLUMN retirement_fund;
ALTER TABLE public.employee DROP COLUMN ssf_pay_to_employee, DROP COLUMN pf_method, DROP COLUMN pf_value, DROP COLUMN pf_base_codes;
"""


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0095_festival_rule'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.AddField('employee', 'ssf_pay_to_employee', models.BooleanField(db_default=False)),
                migrations.AddField('employee', 'pf_method', models.TextField(
                    choices=[('default', 'Default PF'), ('fixed', 'Fixed amount'), ('percent', 'Fixed percentage')], db_default='default')),
                migrations.AddField('employee', 'pf_value', models.DecimalField(max_digits=12, decimal_places=4, blank=True, null=True)),
                migrations.AddField('employee', 'pf_base_codes', ArrayField(models.TextField(), db_default=['BASIC'])),
                migrations.AddField('salarycomponent', 'retirement_fund', models.BooleanField(db_default=False)),
                migrations.AddField('taxdeclaration', 'external_cit', models.DecimalField(max_digits=12, decimal_places=2, db_default=0)),
            ],
        ),
    ]
