"""
Approved travel counts as attendance, not absence (AT-1; RigoHR's Daily Attendance status "Travel"):
`attendance_day.status` may be 'Travel', a working day of an approved trip (approved, settling or settled) without the
punches to be Present. Payroll does not count it as loss of pay.

The days of trips already approved are queued for recalculation; locked days are never rewritten, and the worker leaves
them as payroll has them. Every other day keeps its inputs hash.

Reversible: going back restores the old status list (NOT VALID, so Travel rows already written do not block it).
"""
from django.db import migrations, models

STATUSES = ("'OffShift', 'Holiday', 'WeeklyOff', 'OnLeave', 'Present', 'HalfDay', 'HalfDayLeave', 'Absent', 'Incomplete', "
            "'WFH', 'Unscheduled'")

FORWARD = [
    'ALTER TABLE public.attendance_day DROP CONSTRAINT IF EXISTS attendance_day_status_check',
    f"ALTER TABLE public.attendance_day ADD CONSTRAINT attendance_day_status_check CHECK (status = ANY (ARRAY[{STATUSES}, 'Travel']::text[]))",
    """INSERT INTO public.recompute_queue (employee_id, local_date, reason)
       SELECT DISTINCT t.employee_id, g::date, 'travel_approved'
       FROM public.travel_request t
       CROSS JOIN LATERAL generate_series(t.from_date, t.to_date, interval '1 day') g
       WHERE t.status IN ('approved', 'settling', 'settled')
       ON CONFLICT (employee_id, local_date) DO UPDATE SET enqueued_at = now(), reason = EXCLUDED.reason""",
]
BACKWARD = [
    'ALTER TABLE public.attendance_day DROP CONSTRAINT IF EXISTS attendance_day_status_check',
    f'ALTER TABLE public.attendance_day ADD CONSTRAINT attendance_day_status_check CHECK (status = ANY (ARRAY[{STATUSES}]::text[])) NOT VALID',
]


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0051_shift_versions'),
    ]

    operations = [
        migrations.AlterField(
            model_name='attendanceday',
            name='status',
            field=models.TextField(choices=[('OffShift', 'Off shift'), ('Holiday', 'Holiday'), ('WeeklyOff', 'Weekly off'), ('OnLeave', 'On leave'), ('Present', 'Present'), ('HalfDay', 'Half day'), ('HalfDayLeave', 'Half day leave'), ('Absent', 'Absent'), ('Incomplete', 'Incomplete'), ('WFH', 'Work from home'), ('Unscheduled', 'Unscheduled'), ('Travel', 'Travel')]),
        ),
        migrations.RunSQL(FORWARD, BACKWARD),
    ]
