"""
Festival allowance rules (PS-4): Rigo's "Days to deduct for Workdays calculation" as three choices, Unpaid Leaves days,
Absent days and Stop Payment days.

- deduct_absent: NULL on the rules that exist, which keeps their count as it was (absent days were deducted together
  with unpaid days when deduct_unpaid was on). A rule saved from now on stores true or false.
- deduct_stop_pay: false, as before (stopped days were never deducted).

Nothing an existing rule pays changes. Reversible: going back drops the columns.
"""
from django.db import migrations, models

FORWARD = r"""
ALTER TABLE public.festival_rule
    ADD COLUMN deduct_absent boolean,
    ADD COLUMN deduct_stop_pay boolean NOT NULL DEFAULT false;
"""

REVERSE = r"""
ALTER TABLE public.festival_rule DROP COLUMN deduct_absent, DROP COLUMN deduct_stop_pay;
"""


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0199_merge_2100'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.AddField(model_name='festivalrule', name='deduct_absent', field=models.BooleanField(blank=True, null=True)),
                migrations.AddField(model_name='festivalrule', name='deduct_stop_pay', field=models.BooleanField(db_default=False)),
            ],
        ),
    ]
