"""
The Auto OT Rule per employee (AT-23): employee_attendance_rule.ot_policy, the person's own overtime threshold,
rounding, daily and weekly caps and multiplier over the company's attendance policy (null follows the company). The
attendance engine reads it when the day is calculated.

Add-only and reversible.
"""
from django.db import migrations, models

FORWARD = r"""
ALTER TABLE public.employee_attendance_rule ADD COLUMN ot_policy jsonb;
ALTER TABLE public.employee_attendance_rule ADD CONSTRAINT employee_attendance_rule_ot_policy_check
    CHECK ((ot_policy IS NULL OR jsonb_typeof(ot_policy) = 'object'));
"""

REVERSE = r"""
ALTER TABLE public.employee_attendance_rule DROP COLUMN ot_policy;
"""


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0063_manual_attendance_month'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.AddField(model_name='employeeattendancerule', name='ot_policy',
                                    field=models.JSONField(blank=True, null=True)),
            ],
        ),
    ]
