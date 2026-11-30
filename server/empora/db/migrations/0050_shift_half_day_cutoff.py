"""
Half-day leave measured against the worked half (AT-2, B2): shift.half_day_cutoff is the time a shift splits into its
two halves, RigoHR's "Half day leave cut-off" (Office Time). A first-half leave expects the arrival at the cut-off and
a second-half leave the departure; the leave half counts toward the half-day and absent thresholds. NULL means the
middle of the shift (attendance/repo.py half_day_cutoff).

Days with approved half-day leave (or an approved half-day correction) are queued for recalculation, since their
measure changes; the worker recalculates them and never rewrites a locked day.

Add-only. Reversible: going back drops the column (queued days are simply recalculated with the old rule).
"""
from django.db import migrations, models

FORWARD = r"""
ALTER TABLE public.shift ADD COLUMN half_day_cutoff time;

INSERT INTO public.recompute_queue (employee_id, local_date, reason)
SELECT employee_id, local_date, 'half_day_cutoff' FROM (
    SELECT lr.employee_id, g::date AS local_date
    FROM public.leave_request lr
    CROSS JOIN LATERAL generate_series(lr.from_date, lr.to_date, interval '1 day') g
    WHERE lr.status = 'approved' AND lr.from_time IS NULL AND lr.half_day IS NOT NULL
    UNION
    SELECT r.employee_id, r.local_date
    FROM public.regularisation_request r
    WHERE r.status = 'approved' AND r.kind = 'half_day'
) d
ON CONFLICT (employee_id, local_date) DO UPDATE SET enqueued_at = now(), reason = EXCLUDED.reason;
"""

REVERSE = r"""
ALTER TABLE public.shift DROP COLUMN half_day_cutoff;
"""


class Migration(migrations.Migration):

    dependencies = [
        ('empora', '0046_placeholder_sign_in_domain'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(FORWARD, REVERSE)],
            state_operations=[
                migrations.AddField(model_name='shift', name='half_day_cutoff',
                                    field=models.TimeField(blank=True, null=True)),
            ],
        ),
    ]
