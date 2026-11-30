"""
Separation pay flags as RigoHR names them on Set Separation (EV-5):

* employee_exit.do_not_process_pay ("Do not process pay"): pay runs leave the person out from the month of the
  separation date until the flag is cleared; pre-flight names them. The final settlement still pays the month.
* employee_exit.without_settlement ("Without settlement", Rigo's "Record only"): no final settlement is expected and the
  exit completes without one.
* employee_exit.flags_note: why HR set either flag.

Add-only: every existing exit keeps both flags off and works as before. Reversible.
"""
from django.db import migrations, models

FORWARD = r"""
ALTER TABLE public.employee_exit
    ADD COLUMN do_not_process_pay boolean DEFAULT false NOT NULL,
    ADD COLUMN without_settlement boolean DEFAULT false NOT NULL,
    ADD COLUMN flags_note text;
"""

REVERSE = r"""
ALTER TABLE public.employee_exit DROP COLUMN flags_note, DROP COLUMN without_settlement, DROP COLUMN do_not_process_pay;
"""


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0046_placeholder_sign_in_domain'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.AddField(model_name='employeeexit', name='do_not_process_pay',
                                    field=models.BooleanField(db_default=False)),
                migrations.AddField(model_name='employeeexit', name='without_settlement',
                                    field=models.BooleanField(db_default=False)),
                migrations.AddField(model_name='employeeexit', name='flags_note',
                                    field=models.TextField(blank=True, null=True)),
            ],
        ),
    ]
