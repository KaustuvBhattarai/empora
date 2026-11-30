"""
Per-head tax treatment (PS-1): a head is Regular (projected over the rest of the year) or One time (counted only in the
month it is paid), and its tax may be recovered in the month it is paid instead of being spread. The heads the engine
already treated as one-off become One time, so every existing payslip recalculates to the same tax.
"""
from django.db import migrations, models

FORWARD = r"""
ALTER TABLE public.salary_component
    ADD COLUMN tax_treatment text NOT NULL DEFAULT 'regular' CHECK (tax_treatment IN ('regular', 'one_time')),
    ADD COLUMN tax_on_payment boolean NOT NULL DEFAULT false;
UPDATE public.salary_component SET tax_treatment = 'one_time'
 WHERE code IN ('OT', 'FESTIVAL', 'BONUS', 'ARREARS', 'LEAVE_ENCASH', 'NOTICE_PAY', 'ABSENCE', 'ADVANCE');
"""

REVERSE = r"""
ALTER TABLE public.salary_component DROP COLUMN tax_on_payment, DROP COLUMN tax_treatment;
"""


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0090_employee_tax_mode'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.AddField(model_name='salarycomponent', name='tax_treatment',
                                    field=models.TextField(choices=[('regular', 'Regular'), ('one_time', 'One time')],
                                                           db_default='regular')),
                migrations.AddField(model_name='salarycomponent', name='tax_on_payment', field=models.BooleanField(db_default=False)),
            ],
        ),
    ]
