"""
Leave encashment caps per type, as RigoHR's Leave Types and Rules hold them (PR-6; the fields are LV-3's):

* carry_forward_cap: the most days carried into the next leave year (RigoHR "yearly max carry forward"); null = the
  type's max_balance, as before.
* year_end_encash_cap: the most days paid out at year end ("encash at year end"); 0 = never at year end; null = no cap.
* separation_encash_cap: the most days paid out when the employee leaves ("encash on retirement"); null = no cap.
* year_end_order: which comes first at year end, 'carry_first' (RigoHR's "Carry Forward" first priority) or
  'encash_first'.

The columns are added only if missing, so this sits alongside the leave year-end work (LV-3) adding the same ones.
No company's values change: the caps start empty (no limit, as before) and the encashment divisor setting is left
as each company saved it. HKU's RigoHR values (home leave 90/20/90, sick leave 45/45/45, carry forward first; "Fixed
30 days") are set through its own settings when its data is loaded.
Reversible (the columns are dropped).
"""
from django.db import migrations, models

FORWARD = r"""
ALTER TABLE public.leave_type
    ADD COLUMN IF NOT EXISTS carry_forward_cap numeric(7,3),
    ADD COLUMN IF NOT EXISTS year_end_encash_cap numeric(7,3),
    ADD COLUMN IF NOT EXISTS separation_encash_cap numeric(7,3),
    ADD COLUMN IF NOT EXISTS year_end_order text DEFAULT 'carry_first'::text NOT NULL;
DO $$ BEGIN
    ALTER TABLE public.leave_type ADD CONSTRAINT leave_type_year_end_order_check
        CHECK ((year_end_order = ANY (ARRAY['carry_first'::text, 'encash_first'::text])));
EXCEPTION WHEN duplicate_object THEN NULL; END $$;
"""

REVERSE = r"""
ALTER TABLE public.leave_type DROP CONSTRAINT IF EXISTS leave_type_year_end_order_check;
ALTER TABLE public.leave_type DROP COLUMN IF EXISTS year_end_order, DROP COLUMN IF EXISTS separation_encash_cap,
    DROP COLUMN IF EXISTS year_end_encash_cap, DROP COLUMN IF EXISTS carry_forward_cap;
"""


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0130_separation_pay_flags'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.AddField(model_name='leavetype', name='carry_forward_cap',
                                    field=models.DecimalField(max_digits=7, decimal_places=3, blank=True, null=True)),
                migrations.AddField(model_name='leavetype', name='year_end_encash_cap',
                                    field=models.DecimalField(max_digits=7, decimal_places=3, blank=True, null=True)),
                migrations.AddField(model_name='leavetype', name='separation_encash_cap',
                                    field=models.DecimalField(max_digits=7, decimal_places=3, blank=True, null=True)),
                migrations.AddField(model_name='leavetype', name='year_end_order',
                                    field=models.TextField(choices=[('carry_first', 'Carry forward first'),
                                                                    ('encash_first', 'Encash first')],
                                                           db_default='carry_first')),
            ],
        ),
    ]
