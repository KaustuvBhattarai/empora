"""
Festival allowance rules (PS-4): Rigo's "Eligibility date" as any day of the year, not only a day of the payment month,
and where the days of service are counted from.

- eligibility_bs_month: the BS month of the eligibility date (eligibility_day is its day). NULL, as on every rule that
  exists, means the payment month, as before.
- eligibility_festival: a festival day of Empora's public-holiday catalogue (empora/shifts/holiday_catalog.py, e.g.
  'ghatasthapana'). In a year the catalogue dates it, it is the eligibility date; in another year the month and day
  above are. NULL on every rule that exists.
- count_from: 'join' counts the days of service from the date of joining, as before (the default every rule that exists
  gets); 'last_transfer' from the later of joining, the last branch transfer and the last rejoining.

Nothing an existing rule pays changes. Reversible: going back drops the columns.
"""
from django.db import migrations, models

FORWARD = r"""
ALTER TABLE public.festival_rule
    ADD COLUMN eligibility_bs_month smallint CHECK (eligibility_bs_month BETWEEN 1 AND 12),
    ADD COLUMN eligibility_festival text CHECK (eligibility_festival ~ '^[a-z0-9_]{1,60}$'),
    ADD COLUMN count_from text NOT NULL DEFAULT 'join' CHECK (count_from IN ('join', 'last_transfer'));
"""

REVERSE = r"""
ALTER TABLE public.festival_rule DROP COLUMN eligibility_bs_month, DROP COLUMN eligibility_festival, DROP COLUMN count_from;
"""


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0399_merge_0101b'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.AddField(model_name='festivalrule', name='eligibility_bs_month',
                                    field=models.SmallIntegerField(blank=True, null=True)),
                migrations.AddField(model_name='festivalrule', name='eligibility_festival',
                                    field=models.TextField(blank=True, null=True)),
                migrations.AddField(model_name='festivalrule', name='count_from',
                                    field=models.TextField(choices=[('join', 'Date of joining'),
                                                                    ('last_transfer', 'Last branch transfer or rejoining')],
                                                           db_default='join')),
            ],
        ),
    ]
