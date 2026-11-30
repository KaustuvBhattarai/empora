"""
Income tax per employee (PS-6), as Rigo's Accounts & Tax has it: tax on the slabs (the default), a fixed flat rate of
the month's taxable pay ("Fixed Tax Rate"), or no tax at all ("Do not calculate tax").
"""
from django.db import migrations, models

FORWARD = r"""
ALTER TABLE public.employee
    ADD COLUMN tax_mode text NOT NULL DEFAULT 'slab' CHECK (tax_mode IN ('slab', 'flat', 'none')),
    ADD COLUMN flat_tax_rate numeric(6,4) CHECK (flat_tax_rate IS NULL OR (flat_tax_rate > 0 AND flat_tax_rate <= 1)),
    ADD CONSTRAINT employee_flat_tax_rate_set CHECK (tax_mode <> 'flat' OR flat_tax_rate IS NOT NULL);
"""

REVERSE = r"""
ALTER TABLE public.employee DROP CONSTRAINT employee_flat_tax_rate_set, DROP COLUMN flat_tax_rate, DROP COLUMN tax_mode;
"""


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0046_placeholder_sign_in_domain'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.AddField(model_name='employee', name='tax_mode',
                                    field=models.TextField(choices=[('slab', 'Slabs'), ('flat', 'Flat rate'), ('none', 'Not calculated')],
                                                           db_default='slab')),
                migrations.AddField(model_name='employee', name='flat_tax_rate',
                                    field=models.DecimalField(blank=True, decimal_places=4, max_digits=6, null=True)),
            ],
        ),
    ]
