"""
Social security tax on its own payslip line (PR-2): every company with income tax gets the statutory SST deduction,
sorted just before TDS. Salary structures need no new version: SST goes wherever TDS is.
"""
from django.db import migrations

FORWARD = r"""
INSERT INTO public.salary_component (company_id, code, name_en, name_ne, type, depends_on_payment_days, taxable, statutory,
                                     rounding, sort_order, active, prorate_service)
SELECT company_id, 'SST', 'Social security tax (SST)', 'सामाजिक सुरक्षा कर', 'deduction', false, false, true, 'rupee',
       sort_order - 1, true, false
  FROM public.salary_component
 WHERE code = 'TDS'
ON CONFLICT (company_id, code) DO NOTHING;
"""

REVERSE = r"""
DELETE FROM public.salary_component WHERE code = 'SST' AND statutory;
"""


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0093_opening_balance_split'),
    ]

    operations = [
        migrations.RunSQL(FORWARD, REVERSE),
    ]
