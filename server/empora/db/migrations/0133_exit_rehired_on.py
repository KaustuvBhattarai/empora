"""
Rehire from Exits (EV-11): employee_exit.rehired_on is the date a completed exit's person came back (RigoHR's
"Rehired Date" on Employee Separation › Rehired). It is set when the rehire event is applied.

Add-only: every existing exit stays not rehired. Reversible.
"""
from django.db import migrations, models

FORWARD = r"""
ALTER TABLE public.employee_exit ADD COLUMN rehired_on date;
"""

REVERSE = r"""
ALTER TABLE public.employee_exit DROP COLUMN rehired_on;
"""


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0132_exit_settlement'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.AddField(model_name='employeeexit', name='rehired_on',
                                    field=models.DateField(blank=True, null=True)),
            ],
        ),
    ]
