"""
Removing a wrong punch (AT-24; RigoHR's Daily Attendance › Delete attendance): `attendance_change_request.kind` may be
'void_punch', a removal entered by hand that counts against the daily limits for a second HR user (SEC-C-03), as a
manual punch does. The removal itself is a punch_event with source 'void' superseding the punch, so no table changes.

Reversible: going back restores the old kind list (NOT VALID, so removals already recorded do not block it).
"""
from django.db import migrations, models

FORWARD = [
    'ALTER TABLE public.attendance_change_request DROP CONSTRAINT IF EXISTS attendance_change_request_kind_check',
    "ALTER TABLE public.attendance_change_request ADD CONSTRAINT attendance_change_request_kind_check "
    "CHECK (kind = ANY (ARRAY['manual_punch'::text, 'upload'::text, 'void_punch'::text]))",
]
BACKWARD = [
    'ALTER TABLE public.attendance_change_request DROP CONSTRAINT IF EXISTS attendance_change_request_kind_check',
    "ALTER TABLE public.attendance_change_request ADD CONSTRAINT attendance_change_request_kind_check "
    "CHECK (kind = ANY (ARRAY['manual_punch'::text, 'upload'::text])) NOT VALID",
]


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0053_salary_attendance'),
    ]

    operations = [
        migrations.AlterField(
            model_name='attendancechangerequest',
            name='kind',
            field=models.TextField(choices=[('manual_punch', 'Manual punch'), ('upload', 'Attendance upload'), ('void_punch', 'Remove punch')]),
        ),
        migrations.RunSQL(FORWARD, BACKWARD),
    ]
