"""
Proration for days employed, apart from the unpaid-leave deduction (PS-2): a head may be prorated for a joiner's or a
leaver's month without deducting unpaid leave (Rigo's "Do not deduct salary for Unpaid Leaves"). Every existing head
keeps its result: it is prorated for days employed exactly when it was prorated by paid days before.
"""
from django.db import migrations, models

FORWARD = r"""
ALTER TABLE public.salary_component ADD COLUMN prorate_service boolean NOT NULL DEFAULT true;
UPDATE public.salary_component SET prorate_service = depends_on_payment_days;
"""

REVERSE = r"""
ALTER TABLE public.salary_component DROP COLUMN prorate_service;
"""


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0091_component_tax_treatment'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.AddField(model_name='salarycomponent', name='prorate_service', field=models.BooleanField(db_default=True)),
            ],
        ),
    ]
