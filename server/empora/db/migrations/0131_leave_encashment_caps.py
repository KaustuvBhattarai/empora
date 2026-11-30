"""
Leave encashment caps per type, as RigoHR's Leave Types and Rules hold them (PR-6; the fields are LV-3's):

* carry_forward_cap: the most days carried into the next leave year (RigoHR "yearly max carry forward"); null = the
  type's max_balance, as before.
* year_end_encash_cap: the most days paid out at year end ("encash at year end"); 0 = never at year end; null = no cap.
* separation_encash_cap: the most days paid out when the employee leaves ("encash on retirement"); null = no cap.
* year_end_order: which comes first at year end, 'carry_first' (RigoHR's "Carry Forward" first priority) or
  'encash_first'.

The columns are added only if missing, so this sits alongside the leave year-end work (LV-3) adding the same ones.
Home leave (Rigo's Annual Leave) and sick leave take HKU's values from RigoHR where nothing is set yet: home leave
carries 90, pays 20 at year end and 90 on leaving, carry forward first; sick leave 45, 45 and 45, carry forward first.

The leave encashment divisor becomes RigoHR's "Fixed 30 days" (days × basic ÷ 30) where a company still has the old
seeded "Days in the month" (every company was seeded with it; nobody chose it); Settings › Payroll can switch it back.
Reversible (the columns are dropped; the divisor setting stays as it is).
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
UPDATE public.leave_type SET carry_forward_cap = 90, year_end_encash_cap = 20, separation_encash_cap = 90
    WHERE code = 'HOME' AND carry_forward_cap IS NULL AND year_end_encash_cap IS NULL AND separation_encash_cap IS NULL;
UPDATE public.leave_type SET carry_forward_cap = 45, year_end_encash_cap = 45, separation_encash_cap = 45
    WHERE code = 'SICK' AND carry_forward_cap IS NULL AND year_end_encash_cap IS NULL AND separation_encash_cap IS NULL;
UPDATE public.company_setting SET value = jsonb_set(value, '{encashmentDivisor}', '"fixed_30"')
    WHERE key = 'payroll.policy' AND value->>'encashmentDivisor' = 'bs_days';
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
