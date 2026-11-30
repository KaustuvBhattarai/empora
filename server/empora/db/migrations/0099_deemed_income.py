"""
Deemed (non-cash) income (PS-20, Rigo's Deemed income method): a component and payslip line type 'deemed', counted in
taxable pay and not in gross or net pay. Only the allowed values change; no company's numbers change.
"""
from django.db import migrations, models

TYPES = "('earning', 'deduction', 'employer_contribution', 'statistical', 'deemed')"
OLD_TYPES = "('earning', 'deduction', 'employer_contribution', 'statistical')"

FORWARD = f"""
ALTER TABLE public.salary_component DROP CONSTRAINT IF EXISTS salary_component_type_check;
ALTER TABLE public.salary_component ADD CONSTRAINT salary_component_type_check CHECK (type IN {TYPES});
ALTER TABLE public.payslip_line DROP CONSTRAINT IF EXISTS payslip_line_type_check;
ALTER TABLE public.payslip_line ADD CONSTRAINT payslip_line_type_check CHECK (type IN {TYPES});
"""

REVERSE = f"""
ALTER TABLE public.payslip_line DROP CONSTRAINT payslip_line_type_check;
ALTER TABLE public.payslip_line ADD CONSTRAINT payslip_line_type_check CHECK (type IN {OLD_TYPES});
ALTER TABLE public.salary_component DROP CONSTRAINT salary_component_type_check;
ALTER TABLE public.salary_component ADD CONSTRAINT salary_component_type_check CHECK (type IN {OLD_TYPES});
"""

CHOICES = [('earning', 'Earning'), ('deduction', 'Deduction'), ('employer_contribution', 'Employer contribution'),
           ('statistical', 'Statistical'), ('deemed', 'Deemed (non-cash) income')]


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0098_donation_entry'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.AlterField(model_name='salarycomponent', name='type', field=models.TextField(choices=CHOICES)),
                migrations.AlterField(model_name='payslipline', name='type', field=models.TextField(choices=CHOICES)),
            ],
        ),
    ]
