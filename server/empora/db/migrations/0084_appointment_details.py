"""
Add Employee as Rigo has it (docs/rigo-parity 01 CH-2): how the person was hired and their appointment letter, and the
office extension and mobile.

* employee.hiring_method: free_competition, direct_hire or referral (Rigo's three); hiring_reference: who referred
  them or the vacancy notice.
* employee.appointment_letter_no and appointment_letter_date. The appointment date is the join date.
* employee.work_extension and work_mobile, beside the office phone (work_phone) and office e-mail (email).

Add-only and reversible.
"""
from django.db import migrations, models

FORWARD = r"""
ALTER TABLE public.employee
    ADD COLUMN hiring_method text,
    ADD COLUMN hiring_reference text,
    ADD COLUMN appointment_letter_no text,
    ADD COLUMN appointment_letter_date date,
    ADD COLUMN work_extension text,
    ADD COLUMN work_mobile text,
    ADD CONSTRAINT employee_hiring_method_check
        CHECK (hiring_method = ANY (ARRAY['free_competition'::text, 'direct_hire'::text, 'referral'::text])),
    ADD CONSTRAINT employee_hiring_reference_check CHECK (length(hiring_reference) <= 120),
    ADD CONSTRAINT employee_appointment_letter_no_check CHECK (length(appointment_letter_no) <= 60),
    ADD CONSTRAINT employee_work_extension_check CHECK (length(work_extension) <= 10),
    ADD CONSTRAINT employee_work_mobile_check CHECK (length(work_mobile) <= 30);
"""

REVERSE = r"""
ALTER TABLE public.employee
    DROP COLUMN work_mobile,
    DROP COLUMN work_extension,
    DROP COLUMN appointment_letter_date,
    DROP COLUMN appointment_letter_no,
    DROP COLUMN hiring_reference,
    DROP COLUMN hiring_method;
"""

HIRING = [('free_competition', 'Free competition'), ('direct_hire', 'Direct hire'), ('referral', 'Referral')]


def text(**kw):
    return models.TextField(blank=True, null=True, **kw)


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0083_personal_information'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.AddField('employee', 'hiring_method', text(choices=HIRING)),
                migrations.AddField('employee', 'hiring_reference', text()),
                migrations.AddField('employee', 'appointment_letter_no', text()),
                migrations.AddField('employee', 'appointment_letter_date', models.DateField(blank=True, null=True)),
                migrations.AddField('employee', 'work_extension', text()),
                migrations.AddField('employee', 'work_mobile', text()),
            ],
        ),
    ]
