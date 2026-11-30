"""
Accounts & Tax keeps one source for income tax (docs/rigo-parity PS-13 with PS-6): "Do not calculate tax" and "Fixed
tax rate" are the employee's tax_mode and flat_tax_rate (migration 0048), which pay runs act on, so the separate
employee_pay_profile.no_tax and fixed_tax_rate columns (0101) go.

Data: a Yes in no_tax or a rate in fixed_tax_rate is carried into the employee's tax mode first, where the employee is
still on the slabs (a mode already set wins).
"""
from django.db import migrations

FORWARD = """
UPDATE public.employee e SET tax_mode = 'none', flat_tax_rate = NULL
  FROM public.employee_pay_profile p
 WHERE p.employee_id = e.id AND p.no_tax IS TRUE AND e.tax_mode = 'slab';
UPDATE public.employee e SET tax_mode = 'flat', flat_tax_rate = round(p.fixed_tax_rate / 100, 4)
  FROM public.employee_pay_profile p
 WHERE p.employee_id = e.id AND p.fixed_tax_rate > 0 AND e.tax_mode = 'slab';
ALTER TABLE public.employee_pay_profile DROP CONSTRAINT employee_pay_profile_fixed_tax_rate_check;
ALTER TABLE public.employee_pay_profile DROP COLUMN fixed_tax_rate, DROP COLUMN no_tax;
"""

REVERSE = """
ALTER TABLE public.employee_pay_profile ADD COLUMN fixed_tax_rate numeric(5,2), ADD COLUMN no_tax boolean;
ALTER TABLE public.employee_pay_profile ADD CONSTRAINT employee_pay_profile_fixed_tax_rate_check
    CHECK (((fixed_tax_rate >= (0)::numeric) AND (fixed_tax_rate <= (100)::numeric)));
"""


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0102_education_fee'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.RemoveField(model_name='employeepayprofile', name='fixed_tax_rate'),
                migrations.RemoveField(model_name='employeepayprofile', name='no_tax'),
            ],
        ),
    ]
